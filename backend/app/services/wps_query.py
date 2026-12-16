import asyncio
import base64
import hashlib
import json
import os
import time

import httpx
from cryptography.hazmat.decrepit.ciphers.modes import OFB
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms

BASE_URL = 'https://f-api.wps.cn'
SIGN_KEY = 'ptkAOFdsOFbvm9qQR50IHmVIUMcSSw3vsQh'
SIGN_CODE = 'REFORM202006166U9R63MRV'
ALGORITHM = 'aes-128-ofb'
HEADERS = {
    'accept': 'application/json, text/plain, */*',
    'content-type': 'application/json; charset=utf-8',
    'origin': 'https://web.wps.cn',
    'referer': 'https://web.wps.cn/',
    'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
}


class WpsQueryError(RuntimeError):
    pass


def encrypt_body(payload, key_b64):
    iv = os.urandom(16)
    encryptor = Cipher(algorithms.AES(base64.b64decode(key_b64)), OFB(iv)).encryptor()
    data = encryptor.update(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()) + encryptor.finalize()
    return base64.b64encode(data).decode(), base64.b64encode(iv).decode()


def decrypt_body(text, iv_b64, key_b64):
    decryptor = Cipher(algorithms.AES(base64.b64decode(key_b64)), OFB(base64.b64decode(iv_b64))).decryptor()
    data = decryptor.update(base64.b64decode(text)) + decryptor.finalize()
    return json.loads(data.decode())


def sign_headers(path, timestamp=None):
    date = str(timestamp if timestamp is not None else int(time.time() * 1000))
    content_md5 = hashlib.md5(path.encode()).hexdigest()
    digest = hashlib.sha1(f'{SIGN_KEY}{content_md5}{date}'.encode()).hexdigest()
    return {'x-date': date, 'content-md5': content_md5, 'authorization': f'WPS-2:{SIGN_CODE}:{digest}'}


class WpsQueryClient:
    def __init__(self, share_id, timeout=20):
        self.share_id = share_id
        self._key = None
        self._http = httpx.AsyncClient(base_url=BASE_URL, timeout=timeout, headers=HEADERS)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.close()

    async def close(self):
        await self._http.aclose()

    async def _load_key(self):
        try:
            res = await self._http.get('/ksenquiry/api/v3/config')
        except httpx.HTTPError as exc:
            raise WpsQueryError('快查配置接口网络异常，请稍后重试') from exc
        if res.status_code != 200:
            raise WpsQueryError(f'获取快查配置失败（HTTP {res.status_code}）')
        try:
            data = res.json()
            self._key = data['data']['encrypt']['aes_key']
        except (ValueError, KeyError, TypeError):
            raise WpsQueryError('快查配置返回格式异常') from None

    async def _request(self, method, path, body=None, headers=None, encrypt=True):
        if self._key is None:
            await self._load_key()
        req_headers = {**sign_headers(path), **(headers or {})}
        content = None
        if encrypt:
            req_headers['x-encrypt-alg'] = ALGORITHM
            if method != 'GET' and body is not None:
                content, iv = encrypt_body(body, self._key)
                req_headers['x-encrypt-iv'] = iv
        elif method != 'GET' and body is not None:
            content = json.dumps(body)
        try:
            res = await self._http.request(method, path, headers=req_headers, content=content)
        except httpx.HTTPError as exc:
            raise WpsQueryError('快查接口网络异常，请稍后重试') from exc
        iv = res.headers.get('x-encrypt-iv')
        try:
            data = decrypt_body(res.text, iv, self._key) if iv else res.json()
        except (ValueError, TypeError):
            raise WpsQueryError(f'快查接口返回无法解析（HTTP {res.status_code}）') from None
        return data

    async def verify(self, verifies):
        data = await self._request(
            'POST', f'/ksenquiry/api/v3/campaign/{self.share_id}/verify',
            {'verifies': verifies, 'captchaParam': ''},
        )
        if data.get('code') != 0:
            raise WpsQueryError(f"快查验证失败：{data.get('result') or data.get('data') or '未知错误'}")
        try:
            return data['data']['token']
        except (KeyError, TypeError):
            raise WpsQueryError('快查验证返回格式异常') from None

    async def query_value(self, value, page_size=100):
        verifies = [{'item': value}]
        token = await self.verify(verifies)
        rows = []
        for page in range(1, 51):
            data = await self._request(
                'POST', f'/ksenquiry/api/v3/campaign/{self.share_id}/query',
                {'verifies': verifies, 'pageNum': page, 'pageSize': page_size},
                headers={'x-query-token': token},
            )
            if data.get('code') != 0:
                raise WpsQueryError(f"快查查询失败：{data.get('result') or data.get('data') or '未知错误'}")
            batch = data.get('data') or []
            if not isinstance(batch, list):
                raise WpsQueryError('快查查询返回格式异常')
            rows.extend(batch)
            if len(batch) < page_size:
                break
        return rows
