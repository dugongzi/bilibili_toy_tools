import asyncio
import socket
import ssl
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from app.services import proxy_pool, runtime_logs


class ProxyParsingTests(unittest.TestCase):
    def test_admin_subscription_includes_full_saved_url(self):
        url = 'https://example.com/subscription/private-path?token=test-value&count=8'
        with tempfile.TemporaryDirectory() as directory, patch.object(proxy_pool, 'key_path', return_value=Path(directory) / 'key'):
            encrypted = proxy_pool.cipher(create=True).encrypt(url.encode()).decode()
            row = SimpleNamespace(id='subscription-id', display='https://example.com', encrypted_url=encrypted,
                                  enabled=True, interval_minutes=60, last_update=None, last_result='',
                                  next_update=None, lease_until=None, progress_total=0, progress_done=0,
                                  progress_failed=0)
            result = proxy_pool.public_subscription(row)
            self.assertEqual(result['url'], url)
            self.assertEqual(result['display'], 'https://example.com')

    def test_supported_and_rejected_formats(self):
        value, display = proxy_pool.parse_proxy('socks5://user:password@Example.com:1080')
        self.assertEqual(value, 'socks5://user:password@example.com:1080')
        self.assertNotIn('password', display)
        self.assertNotIn('user', display)
        for scheme in ('http', 'https', 'socks4', 'socks5'):
            parsed, display = proxy_pool.parse_proxy(f'{scheme}://Example.com:1080')
            self.assertEqual(parsed, f'{scheme}://example.com:1080')
            self.assertEqual(display, f'{scheme}://example.com:1080')
        for invalid in ('ftp://example.com:80', 'socks5://example.com', 'socks5://example.com:1/path',
                        'socks5://user@example.com:1080', 'socks5://example.com:99999'):
            with self.assertRaises(ValueError):
                proxy_pool.parse_proxy(invalid)

    def test_fallback_protocol_order_starts_with_selected_scheme(self):
        candidates = proxy_pool.proxy_protocol_candidates('socks5://user:pass@Example.com:1080')
        self.assertEqual([value.split('://', 1)[0] for value, _ in candidates],
                         ['socks5', 'socks4', 'https', 'http'])
        self.assertTrue(all('user:pass@' in value for value, _ in candidates))

    def test_encrypted_value_and_redaction(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(proxy_pool, 'key_path', return_value=Path(directory) / 'key'):
            encrypted = proxy_pool.cipher(create=True).encrypt(b'socks5://user:password@example.com:1080')
            self.assertNotIn(b'password', encrypted)
            self.assertNotIn('password', runtime_logs.redact_identity('socks5://user:password@example.com:1080'))
            self.assertNotIn('password', runtime_logs.redact_identity('http://user:password@example.com:8080'))


class ProxyMeasurementTests(unittest.IsolatedAsyncioTestCase):
    def test_tls_eof_is_not_reported_as_certificate_failure(self):
        error = proxy_pool.measurement_error(ssl.SSLEOFError('unexpected EOF'))
        self.assertIn('握手期间关闭', error)
        self.assertNotIn('证书', error)
        cert_error = proxy_pool.measurement_error(ssl.SSLCertVerificationError('self signed certificate'))
        self.assertIn('证书', cert_error)

    def test_proxy_errors_are_labeled_with_the_address_scheme(self):
        error = httpx.ProxyError('400 Bad Request')
        message = proxy_pool.measurement_error(error, 'https://proxy.example:443')
        self.assertIn('HTTPS 代理返回 HTTP 400', message)
        self.assertNotIn('SOCKS5', message)
        socks = proxy_pool.measurement_error(error, 'socks5://proxy.example:1080')
        self.assertIn('SOCKS5 代理协商失败', socks)

    async def test_proxy_clients_disable_proxy_and_destination_tls_verification(self):
        for scheme in ('http', 'https', 'socks4', 'socks5'):
            with self.subTest(scheme=scheme):
                client = proxy_pool.async_client(f'{scheme}://127.0.0.1:9', trust_env=False)
                try:
                    transport = next(iter(client._mounts.values())) if client._mounts else client._transport
                    pool = transport._pool
                    if scheme == 'https':
                        contexts = (pool._proxy_ssl_context, pool._ssl_context)
                    elif scheme == 'socks4':
                        contexts = (pool._ssl_context,)
                    else:
                        contexts = (pool._ssl_context,)
                    self.assertTrue(all(context.verify_mode == 0 and not context.check_hostname for context in contexts))
                finally:
                    await client.aclose()
        direct = httpx.AsyncClient(trust_env=False)
        try:
            self.assertEqual(direct._transport._pool._ssl_context.verify_mode, 2)
        finally:
            await direct.aclose()

    async def test_fallback_uses_next_protocol_after_failure(self):
        async def fake_measure(value):
            if value.startswith(('socks5://', 'socks4://')):
                return ('failed', None, 'protocol mismatch')
            return ('ok', 23, '')

        with patch.object(proxy_pool, 'measure', new=AsyncMock(side_effect=fake_measure)) as measure:
            url, display, result = await proxy_pool.measure_with_fallback('socks5://127.0.0.1:1080')
        self.assertEqual(url, 'https://127.0.0.1:1080')
        self.assertEqual(display, 'https://127.0.0.1:1080')
        self.assertEqual(result, ('ok', 23, ''))
        self.assertEqual(measure.await_count, 3)

    async def test_http_https_and_socks5_client_schemes_are_accepted(self):
        for scheme in ('http', 'https', 'socks5'):
            with self.subTest(scheme=scheme):
                client = proxy_pool.async_client(f'{scheme}://127.0.0.1:9', trust_env=False)
                await client.aclose()

    async def test_socks4_transport_sends_request_through_proxy(self):
        received = {}

        async def handle(reader, writer):
            try:
                header = await reader.readexactly(8)
                self.assertEqual(header[0:2], b'\x04\x01')
                received['port'] = int.from_bytes(header[2:4], 'big')
                received['address'] = header[4:8]
                await reader.readuntil(b'\x00')
                if header[4:7] == b'\x00\x00\x00':
                    received['domain'] = await reader.readuntil(b'\x00')
                writer.write(b'\x00\x5a\x00\x00\x00\x00\x00\x00')
                await writer.drain()
                request = await reader.readuntil(b'\r\n\r\n')
                received['request'] = request
                writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok')
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        server = await asyncio.start_server(handle, '127.0.0.1', 0)
        port = server.sockets[0].getsockname()[1]
        try:
            async with proxy_pool.async_client(f'socks4://127.0.0.1:{port}', timeout=3) as client:
                response = await client.get('http://127.0.0.1:8081/resource')
            self.assertEqual(response.text, 'ok')
            self.assertEqual(received['address'], b'\x7f\x00\x00\x01')
            self.assertIn(b'GET /resource HTTP/1.1', received['request'])
        finally:
            server.close()
            await server.wait_closed()

    async def test_transient_failure_is_retried_and_can_recover(self):
        first = (('failed', None, 'first failure'), True)
        second = (('ok', 240, ''), False)
        with patch.object(proxy_pool, '_measure_once', new=AsyncMock(side_effect=[first, second])) as attempt, \
                patch.object(proxy_pool.asyncio, 'sleep', new=AsyncMock()):
            result = await proxy_pool.measure('socks5://example.com:1080')
        self.assertEqual(result, ('ok', 240, ''))
        self.assertEqual(attempt.await_count, 2)

    async def test_retry_preserves_each_failure_and_skips_nonretryable(self):
        failures = [(('failed', None, f'error {index}'), True) for index in range(3)]
        with patch.object(proxy_pool, '_measure_once', new=AsyncMock(side_effect=failures)) as attempt, \
                patch.object(proxy_pool.asyncio, 'sleep', new=AsyncMock()):
            result = await proxy_pool.measure('socks5://example.com:1080')
        self.assertEqual(attempt.await_count, 3)
        self.assertTrue(all(f'error {index}' in result[2] for index in range(3)))
        with patch.object(proxy_pool, '_measure_once', new=AsyncMock(return_value=(('failed', None, 'HTTP 429'), False))) as attempt:
            await proxy_pool.measure('socks5://example.com:1080')
        self.assertEqual(attempt.await_count, 1)

    def test_successful_measurement_updates_rank_and_resets_failures(self):
        row = SimpleNamespace(rank_latency_ms=400, consecutive_failures=2)
        proxy_pool.apply_measurement(row, ('ok', 200, ''))
        self.assertEqual(row.rank_latency_ms, 350)
        self.assertEqual(row.consecutive_failures, 0)
        self.assertEqual(row.status, 'ok')
        self.assertEqual(row.latency_ms, 200)

    def test_import_error_diagnosis_is_specific_and_redacted(self):
        self.assertIn('socksio', proxy_pool.measurement_error(ImportError('missing socksio user:secret')))
        message = proxy_pool.measurement_error(ImportError('another package user:secret'))
        self.assertNotIn('SOCKS5', message)
        self.assertNotIn('secret', message)

    async def test_batch_deduplicates_and_preserves_failures(self):
        async def fake_measure(value):
            return ('ok', 12, '') if value == 'good' else ('failed', None, '连接失败')
        with patch.object(proxy_pool, 'measure', new=AsyncMock(side_effect=fake_measure)) as measure:
            results = await proxy_pool.measure_many(['good', 'bad', 'good'])
        self.assertEqual(measure.await_count, 2)
        self.assertEqual(results['good'], ('ok', 12, ''))
        self.assertEqual(results['bad'][0], 'failed')

    async def test_measurement_success_and_failure(self):
        factory = httpx.AsyncClient
        good = factory(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={'code': -101})))
        with patch.object(proxy_pool.httpx, 'AsyncClient', return_value=good):
            status, latency, error = await proxy_pool.measure('socks5://user:pass@localhost:1080')
        self.assertEqual(status, 'ok')
        self.assertIsInstance(latency, int)
        self.assertFalse(error)

        def timeout(request):
            raise httpx.ConnectTimeout('socks5://user:pass@localhost:1080', request=request)
        bad = factory(transport=httpx.MockTransport(timeout))
        with patch.object(proxy_pool.httpx, 'AsyncClient', return_value=bad):
            status, latency, error = await proxy_pool.measure('socks5://user:pass@localhost:1080')
        self.assertEqual(status, 'failed')
        self.assertIsNone(latency)
        self.assertIn('超时', error)
        self.assertIn('socks5://user:pass@localhost:1080', error)
        self.assertIn('httpx.ConnectTimeout', error)

    async def test_http_status_and_bilibili_error_code_are_visible(self):
        factory = httpx.AsyncClient
        for response, expected in (
            (httpx.Response(412, text='secret'), 'HTTP 412'),
            (httpx.Response(429), 'HTTP 429'),
            (httpx.Response(200, json={'code': -352, 'message': 'secret'}), '错误码 -352'),
            (httpx.Response(200, text='secret'), '非 JSON'),
        ):
            with self.subTest(expected=expected):
                client = factory(transport=httpx.MockTransport(lambda req: response))
                with patch.object(proxy_pool.httpx, 'AsyncClient', return_value=client):
                    status, _, error = await proxy_pool.measure('socks5://user:secret@localhost:1080')
                self.assertEqual(status, 'failed')
                self.assertIn(expected, error)
                self.assertNotIn('secret', error)

    async def test_authentication_and_dns_errors_include_original_exception_text(self):
        factory = httpx.AsyncClient
        def auth_error(request):
            raise httpx.ProxyError('authentication failed for user:secret', request=request)
        def dns_error(request):
            try:
                raise socket.gaierror('secret host')
            except socket.gaierror as cause:
                raise httpx.ConnectError('secret', request=request) from cause
        for handler, expected in ((auth_error, '认证'), (dns_error, '域名解析')):
            client = factory(transport=httpx.MockTransport(handler))
            with patch.object(proxy_pool.httpx, 'AsyncClient', return_value=client):
                status, _, error = await proxy_pool.measure('socks5://user:secret@localhost:1080')
            self.assertEqual(status, 'failed')
            self.assertIn(expected, error)
            self.assertIn('secret', error)
            self.assertIn('Traceback', error)

    async def test_unknown_error_includes_original_traceback_and_message(self):
        def fail(request):
            raise RuntimeError('SOCKS handshake failed with detail 42')
        client = httpx.AsyncClient(transport=httpx.MockTransport(fail))
        with patch.object(proxy_pool.httpx, 'AsyncClient', return_value=client):
            status, _, error = await proxy_pool.measure('socks5://example.com:1080')
        self.assertEqual(status, 'failed')
        self.assertIn('Traceback', error)
        self.assertIn('RuntimeError: SOCKS handshake failed with detail 42', error)

    async def test_socks_protocol_error_is_explained_and_traceback_preserved(self):
        from socksio.exceptions import ProtocolError
        def fail(request):
            raise ProtocolError('Malformed reply')
        client = httpx.AsyncClient(transport=httpx.MockTransport(fail))
        with patch.object(proxy_pool.httpx, 'AsyncClient', return_value=client):
            status, _, error = await proxy_pool.measure('socks5://example.com:1080')
        self.assertEqual(status, 'failed')
        self.assertIn('SOCKS5 协议协商失败', error)
        self.assertIn('socksio.exceptions.ProtocolError: Malformed reply', error)


class ProxySubscriptionTests(unittest.IsolatedAsyncioTestCase):
    def test_subscription_count_setting_only_changes_scdn_api_urls(self):
        with patch.object(proxy_pool, '_subscription_fetch_count', 17):
            url = proxy_pool.subscription_url_with_count('https://proxy.scdn.io/api/get_proxy.php?protocol=all&count=2')
            self.assertEqual(url, 'https://proxy.scdn.io/api/get_proxy.php?protocol=all&count=17')
            regular = 'https://example.com/subscription?token=secret'
            self.assertEqual(proxy_pool.subscription_url_with_count(regular), regular)
        self.assertEqual(proxy_pool.subscription_url_with_count(
            'https://proxy.scdn.io/api/get_proxy.php?protocol=http&count=2', 5),
            'https://proxy.scdn.io/api/get_proxy.php?protocol=http&count=5')

    def test_api_json_and_bare_ip_port(self):
        values = proxy_pool.parse_proxy_subscription('{"data":{"proxies":["192.0.2.1:8080","192.0.2.2:1080"]}}')
        self.assertEqual(set(values), {'socks5://192.0.2.1:8080', 'socks5://192.0.2.2:1080'})
        values = proxy_pool.parse_proxy_subscription('{"data":{"proxies":["192.0.2.1:8080"]}}', default_scheme='http')
        self.assertEqual(set(values), {'http://192.0.2.1:8080'})
        values = proxy_pool.parse_proxy_subscription('{"data":{"proxies":["192.0.2.1:8080"]}}', default_scheme=None)
        self.assertEqual(set(values), {'socks5://192.0.2.1:8080'})
        values = proxy_pool.parse_proxy_subscription('{"data":{"proxies":["http://192.0.2.1:8080"]}}')
        self.assertEqual(set(values), {'http://192.0.2.1:8080'})
        self.assertEqual(proxy_pool.subscription_default_scheme('proxy.scdn.io', 'protocol=socks4&count=1'), 'socks4')
        self.assertIsNone(proxy_pool.subscription_default_scheme('proxy.scdn.io', 'protocol=all&count=1'))
        self.assertIsNone(proxy_pool.subscription_default_scheme('proxy.scdn.io', ''))

    def test_subscription_url_display_hides_path_and_token(self):
        _, host, port, display = proxy_pool.parse_subscription_url('https://example.com/private?token=secret')
        self.assertEqual((host, port, display), ('example.com', 443, 'https://example.com'))
        for invalid in ('file:///etc/passwd', 'https://user:pass@example.com/', 'http://example.com/#fragment'):
            with self.assertRaises(ValueError):
                proxy_pool.parse_subscription_url(invalid)

    async def test_fake_ip_and_private_addresses_are_accepted(self):
        from unittest.mock import MagicMock
        loop = asyncio.get_running_loop()
        for address in ('198.18.0.59', '127.0.0.1', '192.168.1.1'):
            with self.subTest(address=address):
                answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, 80))]
                reader = asyncio.StreamReader()
                body = b'socks5://example.com:1080\n'
                reader.feed_data(b'HTTP/1.1 200 OK\r\nContent-Length: ' + str(len(body)).encode() + b'\r\n\r\n' + body)
                reader.feed_eof()
                writer = MagicMock()
                writer.drain = AsyncMock()
                writer.wait_closed = AsyncMock()
                with patch.object(loop, 'getaddrinfo', return_value=answer), \
                        patch.object(asyncio, 'open_connection', return_value=(reader, writer)) as connect:
                    await proxy_pool.fetch_subscription('http://example.com/private?token=secret')
                self.assertEqual(connect.await_args.args[0], address)

    async def test_successful_plain_text_response_and_duplicate(self):
        loop = asyncio.get_running_loop()
        answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('8.8.8.8', 80))]
        reader = asyncio.StreamReader()
        body = b'socks5://example.com:1080\nsocks5://example.com:1080\n'
        reader.feed_data(b'HTTP/1.1 200 OK\r\nContent-Length: ' + str(len(body)).encode() + b'\r\n\r\n' + body)
        reader.feed_eof()
        from unittest.mock import AsyncMock, MagicMock
        writer = MagicMock()
        writer.drain = AsyncMock()
        writer.wait_closed = AsyncMock()
        with patch.object(loop, 'getaddrinfo', return_value=answer), patch.object(asyncio, 'open_connection', return_value=(reader, writer)):
            values = await proxy_pool.fetch_subscription('http://example.com/private?token=secret')
        self.assertEqual(len(values), 1)
        self.assertIn('socks5://example.com:1080', values)

    async def test_subscription_failures_show_safe_http_status_and_line_number(self):
        from unittest.mock import MagicMock
        loop = asyncio.get_running_loop()
        answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('8.8.8.8', 80))]
        for raw, expected in (
            (b'HTTP/1.1 404 Not Found\r\n\r\nsecret', 'HTTP 404'),
            (b'HTTP/1.1 302 Found\r\nLocation: https://example.com/secret\r\n\r\n', 'HTTP 302'),
            (b'HTTP/1.1 200 OK\r\nContent-Length: 20\r\n\r\n\nsocks5://bad:secret', '第 2 行'),
        ):
            with self.subTest(expected=expected):
                reader = asyncio.StreamReader()
                reader.feed_data(raw)
                reader.feed_eof()
                writer = MagicMock()
                writer.drain = AsyncMock()
                writer.wait_closed = AsyncMock()
                with patch.object(loop, 'getaddrinfo', return_value=answer), \
                        patch.object(asyncio, 'open_connection', return_value=(reader, writer)):
                    with self.assertRaises(proxy_pool.SubscriptionFetchError) as raised:
                        await proxy_pool.fetch_subscription('http://example.com/private?token=secret')
                self.assertIn(expected, str(raised.exception))
                self.assertNotIn('secret', str(raised.exception))
