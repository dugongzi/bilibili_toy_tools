import unittest

import httpx

from app.services import wps_query

KEY = 'Y7gqmaiJi+jRF5ZgsM5pjA=='


class WpsQueryTest(unittest.IsolatedAsyncioTestCase):
    def test_signature(self):
        headers = wps_query.sign_headers('/ksenquiry/api/v3/campaign/XGzJNOvU', 1797430115083)
        self.assertEqual(headers['x-date'], '1797430115083')
        self.assertEqual(headers['content-md5'], 'bf7971f32138fdf7eb2ed621b7efedd4')
        self.assertEqual(headers['authorization'],
                         'WPS-2:REFORM202006166U9R63MRV:36c6ce5ea31e0ab247de1a889fee88c236d184dc')

    def test_crypto_roundtrip(self):
        payload = {'verifies': [{'item': 'banner01'}], 'captchaParam': ''}
        content, iv = wps_query.encrypt_body(payload, KEY)
        self.assertEqual(wps_query.decrypt_body(content, iv, KEY), payload)

    async def test_query_flow(self):
        requests = []

        def encrypted(data):
            content, iv = wps_query.encrypt_body(data, KEY)
            return httpx.Response(200, headers={'x-encrypt-iv': iv}, content=content)

        def handler(request):
            requests.append(request)
            path = request.url.path
            if path == '/ksenquiry/api/v3/config':
                return httpx.Response(200, json={'code': 0, 'data': {'encrypt': {'aes_key': KEY}}})
            self.assertTrue(request.headers['authorization'].startswith('WPS-2:REFORM202006166U9R63MRV:'))
            body = wps_query.decrypt_body(request.content.decode(), request.headers['x-encrypt-iv'], KEY)
            if path == '/ksenquiry/api/v3/campaign/SHARE/verify':
                self.assertEqual(body, {'verifies': [{'item': 'banner01'}], 'captchaParam': ''})
                return encrypted({'code': 0, 'result': '', 'data': {'token': 't0k'}})
            if path == '/ksenquiry/api/v3/campaign/SHARE/query':
                self.assertEqual(request.headers['x-query-token'], 't0k')
                rows = [{'fields': {'F': '2026/12/10', 'G': 'banner01', 'H': 1}}] if body['pageNum'] == 1 else []
                return encrypted({'code': 0, 'result': '', 'data': rows})
            return httpx.Response(404)

        async with wps_query.WpsQueryClient('SHARE') as client:
            await client._http.aclose()
            client._http = httpx.AsyncClient(base_url=wps_query.BASE_URL, transport=httpx.MockTransport(handler))
            rows = await client.query_value('banner01', page_size=1)
            self.assertEqual(rows, [{'fields': {'F': '2026/12/10', 'G': 'banner01', 'H': 1}}])
        self.assertEqual(len(requests), 4)

    async def test_error(self):
        def handler(request):
            if request.url.path == '/ksenquiry/api/v3/config':
                return httpx.Response(200, json={'code': 0, 'data': {'encrypt': {'aes_key': KEY}}})
            content, iv = wps_query.encrypt_body({'code': 10000, 'result': '参数错误'}, KEY)
            return httpx.Response(200, headers={'x-encrypt-iv': iv}, content=content)

        async with wps_query.WpsQueryClient('SHARE') as client:
            await client._http.aclose()
            client._http = httpx.AsyncClient(base_url=wps_query.BASE_URL, transport=httpx.MockTransport(handler))
            with self.assertRaisesRegex(wps_query.WpsQueryError, '参数错误'):
                await client.query_value('banner01')
