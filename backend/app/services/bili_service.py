import asyncio
from collections import OrderedDict
from copy import deepcopy
import json
from datetime import datetime, timezone
import re
from time import perf_counter
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import ValidationError
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from app.schemas import CreatorInput, VideoInput
from app.services import runtime_logs
from app.services.runtime_logs import bilibili_logger as logger


class LoggedYoutubeDL(YoutubeDL):
    def urlopen(self, request):
        url = request if isinstance(request, str) else request.url
        headers = getattr(request, 'headers', {})
        data = getattr(request, 'data', None)
        started_at = perf_counter()
        detailed = runtime_logs.details_enabled()
        transaction = runtime_logs.http_transaction(
            getattr(request, 'method', 'POST' if data else 'GET'), url, headers.items() if detailed else (),
            (runtime_logs.body_data(data or b'') if data is None or isinstance(data, bytes)
             else runtime_logs.body_data(complete=False, note='不会为日志读取流式请求正文。')) if detailed else None,
            detailed)
        try:
            response = super().urlopen(request)
        except Exception as exc:
            response = getattr(exc, 'response', None)
            if response is not None:
                transaction['status'] = response.status
                if detailed:
                    transaction['response_headers'] = runtime_logs.raw_text(json.dumps(list(response.headers.items()), ensure_ascii=False))
            runtime_logs.log_http(transaction, started_at, exc, source='app.bilibili')
            raise
        transaction['status'] = response.status
        if detailed:
            transaction['response_headers'] = runtime_logs.raw_text(json.dumps(list(response.headers.items()), ensure_ascii=False))
        original_read = response.read
        original_close = response.close
        captured = bytearray()
        observed = 0
        emitted = False
        streaming = ('text/event-stream' in response.headers.get('Content-Type', '').lower()
                     or response.headers.get('Transfer-Encoding', '').lower() == 'chunked')

        def finish(complete=False, exc=None):
            nonlocal emitted
            if emitted:
                return
            emitted = True
            if detailed:
                transaction['response_body'] = runtime_logs.body_data(captured, observed, complete,
                    '流式响应仅记录元数据，不采集正文。' if streaming else '仅采集 yt-dlp 实际读取的正文。')
            runtime_logs.log_http(transaction, started_at, exc, source='app.bilibili')

        def read_logged(amt=None):
            nonlocal observed
            try:
                chunk = original_read(amt)
            except Exception as exc:
                finish(exc=exc)
                raise
            if detailed and not streaming:
                observed += len(chunk)
                captured.extend(chunk[:max(0, runtime_logs.BODY_BYTES - len(captured))])
            if amt is None or amt < 0 or not chunk and amt != 0:
                finish(complete=not streaming)
            return chunk

        def close_logged():
            try:
                return original_close()
            finally:
                finish()

        response.read = read_logged
        response.close = close_logged
        if streaming:
            finish()
        return response


_client = None
_lock = asyncio.Lock()
_cache = OrderedDict()
_cooldown_until = 0.0
_API = 'https://api.bilibili.com'


async def close_bili_client():
    global _client, _cooldown_until
    if _client is not None:
        await _client.aclose()
        _client = None
    _cache.clear()
    _cooldown_until = 0.0


def _check_limit(response, payload=None):
    global _cooldown_until
    if response.status_code in (412, 429) or (isinstance(payload, dict) and payload.get('code') in (-412, -352)):
        _cooldown_until = perf_counter() + 60
        logger.warning('B 站请求受限 path=%s status=%s', response.request.url.path, response.status_code)
        raise HTTPException(503, 'B 站暂时限制请求，请稍后重试')


async def fetch_data(path, params):
    global _client
    key = (path, tuple(sorted(params.items())))
    async with _lock:
        now = perf_counter()
        if key in _cache:
            expires, data = _cache.pop(key)
            if expires > now:
                _cache[key] = (expires, data)
                return deepcopy(data)
        if now < _cooldown_until:
            raise HTTPException(503, 'B 站暂时限制请求，请稍后重试')
        if _client is None:
            _client = httpx.AsyncClient(timeout=15, headers={
                'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.bilibili.com/',
                'Origin': 'https://www.bilibili.com', 'Accept': 'application/json, text/plain, */*',
            })
        data = await _request_data(_client, path, params)
        ttl = 600 if path == '/x/web-interface/card' else 300
        _cache[key] = (perf_counter() + ttl, deepcopy(data))
        if len(_cache) > 256:
            _cache.popitem(last=False)
        return data


async def _request_data(client, path, params):
    started_at = perf_counter()
    try:
        # Keep the anonymous identifier out of detailed HTTP response logs.
        if not any(c.name == 'buvid3' and c.value and not c.is_expired() for c in client.cookies.jar):
            visitor = await client.get(f'{_API}/x/frontend/finger/spi')
            _check_limit(visitor)
            visitor.raise_for_status()
            info = visitor.json()
            _check_limit(visitor, info)
            buvid = (info.get('data') or {}).get('b_3')
            if info.get('code') != 0 or not isinstance(buvid, str) or not buvid:
                raise HTTPException(502, 'B 站访客会话初始化失败')
            client.cookies.set('buvid3', buvid, domain='api.bilibili.com')
        response = await runtime_logs.upstream_get(client, f'{_API}{path}', params=params)
        _check_limit(response)
        response.raise_for_status()
        payload = response.json()
        _check_limit(response, payload)
        if runtime_logs.details_enabled():
            logger.info('B 站业务响应 path=%s code=%s message=%s',
                        path, payload.get('code'), payload.get('message'))
        else:
            logger.info('B 站业务响应 path=%s code=%s', path, payload.get('code'))
        if payload.get('code') != 0 or not isinstance(payload.get('data'), dict):
            raise HTTPException(502, 'B 站接口拒绝请求或资源不可用，请稍后重试')
        return payload['data']
    except httpx.TimeoutException:
        logger.exception('B 站请求超时 path=%s params=%s 耗时=%.3f秒',
                         path, params, perf_counter() - started_at)
        raise HTTPException(504, 'B 站请求超时，请稍后重试') from None
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        logger.exception('B 站请求或响应处理异常 path=%s params=%s 耗时=%.3f秒',
                         path, params, perf_counter() - started_at)
        raise HTTPException(502, 'B 站响应无效或连接失败，请稍后重试') from None


def creator_from_owner(owner):
    values = {'uid': str(owner['mid']), 'name': owner['name']}
    if owner.get('face'):
        values['avatar_url'] = owner['face']
    return CreatorInput(**values)


async def read_creator(uid):
    data = await fetch_data('/x/web-interface/card', {'mid': uid})
    try:
        card = data['card']
        official = card.get('Official') or {}
        result = CreatorInput(
            uid=str(card['mid']), name=card['name'], followers=card['fans'],
            avatar_url=card.get('face') or '', signature=card.get('sign') or '',
            archive_count=data.get('archive_count', 0), total_likes=data.get('like_num', 0),
            official_role=official.get('role', 0), official_title=official.get('title') or '',
            official_description=official.get('desc') or '', official_type=official.get('type', -1),
        )
        if result.uid != uid:
            logger.error('B 站账号作者不匹配 预期uid=%s 实际uid=%s', uid, result.uid)
            raise ValueError('UID mismatch')
        return result
    except (KeyError, TypeError, ValueError, ValidationError):
        logger.exception('B 站账号资料解析失败 uid=%s', uid)
        raise HTTPException(502, 'B 站账号资料不完整') from None


def video_from_detail(data, creator_id):
    return VideoInput(
        creator_id=creator_id, bvid=data['bvid'], title=data['title'],
        category=(data.get('tname') or '').strip() or '未分类', views=data['stat']['view'], likes=data['stat']['like'],
        published_at=datetime.fromtimestamp(data['pubdate'], timezone.utc),
        cover_url=data['pic'], description=data.get('desc') or '', duration=data['duration'],
        owner_uid=str(data['owner']['mid']), owner_name=data['owner']['name'],
        owner_avatar_url=data['owner'].get('face') or '', owner=data['owner'],
        danmaku=data['stat'].get('danmaku', 0), reply=data['stat'].get('reply', 0),
        favorite=data['stat'].get('favorite', 0), coin=data['stat'].get('coin', 0),
        share=data['stat'].get('share', 0), stat=data['stat'],
    )


async def read_video(bvid, creator_id, uid):
    data = await fetch_data('/x/web-interface/view', {'bvid': bvid})
    try:
        if str(data['owner']['mid']) != uid or data['bvid'] != bvid:
            logger.error('B 站视频归属不匹配 预期uid=%s bvid=%s 实际uid=%s bvid=%s',
                         uid, bvid, data['owner']['mid'], data['bvid'])
            raise HTTPException(422, '视频不属于所选 UP 主')
        return video_from_detail(data, creator_id)
    except (KeyError, TypeError, ValueError, OverflowError, ValidationError):
        logger.exception('B 站视频资料解析失败 bvid=%s', bvid)
        raise HTTPException(502, 'B 站视频资料不完整') from None


async def read_latest_videos(uid, creator_id, progress=None, limit=5):
    async def report(stage, **values):
        if progress is not None:
            await progress({'stage': stage, 'limit': limit, **values})

    await report('list_start', done=0, total=None)
    started_at = perf_counter()
    logger.info('B 站 UP 视频列表获取开始 uid=%s limit=%s', uid, limit)
    try:
        def extract_latest_videos():
            with LoggedYoutubeDL({
                'playlistend': limit,
                'skip_download': True,
                'extract_flat': True,
                'ignoreconfig': True,
                'quiet': True,
                'no_warnings': True,
                'socket_timeout': 15,
                'retries': 0,
                'extractor_retries': 0,
            }) as downloader:
                return downloader.extract_info(
                    f'https://space.bilibili.com/{uid}/video', download=False,
                )

        data = await asyncio.to_thread(extract_latest_videos)
        if runtime_logs.details_enabled():
            logger.info('B 站 yt-dlp 提取结果 uid=%s data=%s', uid, data)
        else:
            logger.info('B 站 yt-dlp 提取完成 uid=%s', uid)
    except DownloadError as exc:
        logger.exception('B 站 UP 视频列表获取失败 uid=%s 耗时=%.3f秒',
                         uid, perf_counter() - started_at)
        raise HTTPException(502, f'B 站视频列表获取失败：{exc}') from None
    except Exception:
        logger.exception('B 站 UP 视频列表获取异常 uid=%s 耗时=%.3f秒',
                         uid, perf_counter() - started_at)
        raise HTTPException(502, 'B 站视频列表获取失败') from None

    try:
        rows = data['entries']
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError('Invalid video list')
        bvids = [row['id'] for row in rows]
        if any(not isinstance(bvid, str) or len(bvid) != 12 or not bvid.startswith('BV') or not bvid.isalnum() for bvid in bvids):
            raise ValueError('Invalid BV identifier')
    except (KeyError, TypeError, ValueError):
        logger.exception('B 站视频列表解析失败 uid=%s', uid)
        raise HTTPException(502, 'B 站视频列表无效') from None

    unique_bvids = list(dict.fromkeys(bvids))
    logger.info('B 站 UP 视频列表获取成功 uid=%s limit=%s 条数=%s 耗时=%.3f秒',
                uid, limit, len(unique_bvids), perf_counter() - started_at)
    total = len(unique_bvids)
    await report('list_done', done=0, total=total)
    videos = []
    for index, bvid in enumerate(unique_bvids, 1):
        await report('detail_start', bvid=bvid, index=index, done=index - 1, total=total)
        try:
            video = await read_video(bvid, creator_id, uid)
        except HTTPException as exc:
            if exc.status_code not in (422, 502, 503, 504):
                raise
            logger.warning('跳过无法读取的视频 uid=%s bvid=%s status=%s', uid, bvid, exc.status_code)
            await report('detail_failed', bvid=bvid, index=index, done=index, total=total,
                         status=exc.status_code, message=str(exc.detail))
            continue
        videos.append(video)
        await report('detail_done', bvid=bvid, index=index, title=video.title, done=index, total=total)
    return videos


async def resolve_video_input(value):
    value = value.strip()
    if re.fullmatch(r'BV[a-zA-Z0-9]{10}', value):
        return value
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise HTTPException(422, '请输入 BV 号或有效的 B 站视频链接') from None
    if parsed.scheme not in ('http', 'https') or parsed.username or parsed.password or port:
        raise HTTPException(422, '请输入 BV 号或有效的 B 站视频链接')
    if parsed.hostname == 'b23.tv' and re.fullmatch(r'/[a-zA-Z0-9]+/?', parsed.path):
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                response = await runtime_logs.upstream_get(client, value)
            target = response.headers.get('location', '')
            if response.is_redirect and urlsplit(target).hostname in ('www.bilibili.com', 'bilibili.com', 'm.bilibili.com'):
                return await resolve_video_input(target)
        except (httpx.HTTPError, ValueError):
            logger.exception('B 站短链解析失败 url=%s', value)
            raise HTTPException(502, '短链解析失败，请稍后重试') from None
        raise HTTPException(422, '短链未指向有效的 B 站视频')
    match = re.fullmatch(r'/video/(BV[a-zA-Z0-9]{10})/?', parsed.path)
    if parsed.hostname not in ('www.bilibili.com', 'bilibili.com', 'm.bilibili.com') or not match:
        raise HTTPException(422, '请输入 BV 号或有效的 B 站视频链接')
    return match[1]


async def read_video_with_creator(value):
    bvid = await resolve_video_input(value)
    data = await fetch_data('/x/web-interface/view', {'bvid': bvid})
    try:
        uid = str(data['owner']['mid'])
        try:
            profile = await read_creator(uid)
        except HTTPException as exc:
            if exc.status_code not in (502, 503, 504):
                raise
            logger.warning('作者完整资料暂不可用，使用视频作者资料 uid=%s', uid)
            profile = creator_from_owner(data['owner'])
        if data['bvid'] != bvid:
            raise ValueError('BV mismatch')
        video = video_from_detail(data, uuid4())
        return profile, video
    except (KeyError, TypeError, ValueError, OverflowError, ValidationError):
        logger.exception('B 站视频及作者资料解析失败 bvid=%s', bvid)
        raise HTTPException(502, 'B 站视频资料不完整') from None


async def verify_triple(bvid: str):
    raise HTTPException(501, '三连校验尚未实现，需要请求者的 B 站身份与授权凭据')
