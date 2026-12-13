import asyncio
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import httpx
from sqlalchemy.exc import OperationalError

from app.config import BACKEND_DIR, settings
from app.db import get_session
from app.main import app
from app.services import runtime_logs, skill_service


class SkillLogTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        for name, value in [('runtime_log_dir', str(self.root)), ('skill_signing_secret', 's' * 32)]:
            patcher = patch.object(settings, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.token = 'A' * 43
        self.task = SimpleNamespace(instruction='private-body', links=[])
        self.link = SimpleNamespace(video_id=uuid4(), position=0, task_digest='digest',
                                    expires_at=time.time() + 3600, analytics_allowed=True)
        self.db = AsyncMock()
        self.db.get.side_effect = lambda model, key: self.link if model.__name__ == 'SkillLink' else SimpleNamespace(user_id=uuid4())
        self.db.scalars.return_value = Mock(all=Mock(return_value=[self.task]))

        async def session():
            yield self.db

        app.dependency_overrides[get_session] = session
        self.addCleanup(app.dependency_overrides.pop, get_session)
        for target, kwargs in [
            ('app.services.skill_service.task_digest', {'return_value': 'digest'}),
            ('app.api.routes.read_qwen_config', {'new': AsyncMock(return_value=({'toy_short_url': ''}, None))}),
            ('app.services.skill_service.render_markdown', {'return_value': 'private-body'}),
            ('app.services.growth_service.record_event', {'new': AsyncMock()}),
        ]:
            patcher = patch(target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)
        trace = '1' * 32
        span = '2' * 16
        self.headers = {'traceparent': f'00-{trace}-{span}-01', 'b3': f'{trace}-{span}',
                        'authorization': 'Bearer private-auth', 'cookie': 'private-cookie',
                        'toyOpenId': 'private-identity'}
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url='http://test')
        self.addAsyncCleanup(self.client.aclose)

    def entries(self):
        files = list((self.root / 'skill错误访问').glob('runtime-*.jsonl'))
        return [json.loads(line) for path in files for line in path.read_text(encoding='utf-8').splitlines()]

    async def check_failure(self, reason, status=404, headers=None, method='GET', token=None):
        path = '/s/' + (token or self.token)
        query = 'toyOpenId=private-query&token=full-query-token&value=%2F&value=two'
        request_headers = self.headers if headers is None else headers
        count = len(self.entries())
        response = await self.client.request(method, path + '?' + query, headers=request_headers)
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(len(self.entries()), count + 1)
        entry = self.entries()[-1]
        self.assertEqual(entry['reason'], reason)
        self.assertIn(reason, entry['details'])
        self.assertEqual(entry['http']['status'], status)
        self.assertEqual(entry['http']['method'], method)
        self.assertEqual(entry['http']['path'], path)
        self.assertEqual(entry['http']['query'], query)
        self.assertEqual(entry['http']['url'], path + '?' + query)
        logged_headers = dict(json.loads(entry['http']['request_headers']))
        for name, value in request_headers.items():
            self.assertEqual(logged_headers[name.lower()], value)
        self.assertEqual(entry['client_ip'], '127.0.0.1')
        self.assertEqual(entry['request_id'], response.headers['x-request-id'])
        self.assertTrue(entry['time'])
        self.assertTrue(any(reason in item['details'] for item in runtime_logs.recent_logs()['items']))
        return entry

    async def test_invalid_and_expired_tokens(self):
        await self.check_failure('token_invalid', token='invalid-token')
        self.link.expires_at = 0
        await self.check_failure('token_expired')
        self.db.get.side_effect = None
        self.db.get.return_value = None
        await self.check_failure('token_not_found')
        with patch.object(settings, 'skill_signing_secret', ''):
            await self.check_failure('signing_unconfigured')

    async def test_invalid_task_and_empty_instruction(self):
        self.db.scalars.return_value.all.return_value = []
        await self.check_failure('task_missing_or_changed')
        self.db.scalars.return_value.all.return_value = [self.task]
        with patch('app.services.skill_service.task_digest', return_value='changed'):
            await self.check_failure('task_missing_or_changed')
        self.task.instruction = ' '
        await self.check_failure('task_instruction_empty')

    async def test_disabled_author_remains_filtered(self):
        self.db.scalars.return_value.all.return_value = []
        await self.check_failure('task_missing_or_changed')
        statement = str(self.db.scalars.call_args.args[0])
        self.assertIn('users.enabled IS true', statement)

    async def test_client_rejection_and_browser_guidance(self):
        entry = await self.check_failure('client_headers_unrecognized', status=200, headers={'traceparent': 'private-auth'})
        self.assertEqual(dict(json.loads(entry['http']['request_headers']))['traceparent'], 'private-auth')
        await self.check_failure('browser_guidance', status=200, headers={'accept': 'text/html'})
        await self.check_failure('browser_guidance', status=200, headers={'sec-fetch-mode': 'navigate'}, method='HEAD')
        await self.check_failure('client_headers_unrecognized', status=200, headers={}, method='HEAD')

    async def test_failed_head(self):
        await self.check_failure('token_invalid', token='invalid-token', method='HEAD')

    async def test_processing_and_database_failures(self):
        with patch('app.services.skill_service.render_markdown', side_effect=ValueError('private-body')):
            entry = await self.check_failure('skill_processing_failed:ValueError', status=500)
            self.assertIn('ValueError: private-body', entry['http']['exception'])
            self.assertIn('Traceback', entry['http']['exception'])
        self.db.get.side_effect = OperationalError('private-body', {}, Exception('private-auth'))
        entry = await self.check_failure('database_failed:OperationalError', status=503)
        self.assertIn('private-body', entry['http']['exception'])
        self.assertIn('private-auth', entry['http']['exception'])

    async def test_failure_with_details_disabled_still_records_raw_request(self):
        runtime_logs.save_config(False)
        await self.check_failure('token_invalid', token='invalid-token')

    async def test_duplicate_headers_preserved(self):
        response = await self.client.get('/s/invalid', headers=[('x-debug', 'one'), ('x-debug', 'two')])
        self.assertEqual(response.status_code, 404)
        self.assertEqual([value for name, value in json.loads(self.entries()[0]['http']['request_headers']) if name == 'x-debug'], ['one', 'two'])

    async def test_success_and_head_do_not_log_failures(self):
        for method in ('GET', 'HEAD'):
            response = await self.client.request(method, '/s/' + self.token, headers=self.headers)
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.entries(), [])
        self.assertFalse((self.root / 'skill错误访问').exists())
        from app.services import growth_service
        growth_service.record_event.assert_awaited_once()

    async def test_logging_failure_does_not_change_response(self):
        for target in ('app.services.runtime_logs.log_skill_failure', 'app.services.runtime_logs._append'):
            with patch(target, side_effect=OSError('disk failed')):
                response = await self.client.get('/s/invalid')
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.text, '404 Not Found')
                with patch('app.services.skill_service.render_markdown', side_effect=ValueError('original failure')):
                    response = await self.client.get('/s/' + self.token, headers=self.headers)
                    self.assertEqual(response.status_code, 500)
                    self.assertEqual(response.json()['code'], 'internal_error')

    async def test_chinese_directory_rotation_and_clear(self):
        with patch.object(settings, 'runtime_log_batch_bytes', 1), patch.object(settings, 'runtime_log_batches', 2):
            for _ in range(3):
                await self.client.get('/s/invalid')
        self.assertEqual(len(list((self.root / 'skill错误访问').glob('runtime-*.jsonl'))), 2)
        self.assertEqual(len(self.entries()), 2)
        runtime_logs.clear_logs()
        self.assertEqual(self.entries(), [])

    async def test_concurrent_requests_write_complete_entries(self):
        responses = await asyncio.gather(*[self.client.get('/s/invalid?index=' + str(index)) for index in range(20)])
        self.assertTrue(all(response.status_code == 404 for response in responses))
        entries = self.entries()
        self.assertEqual(len(entries), 20)
        self.assertEqual(len({entry['request_id'] for entry in entries}), 20)
        self.assertEqual({entry['http']['query'] for entry in entries}, {f'index={index}' for index in range(20)})

    async def test_directory_resolution(self):
        with patch.object(settings, 'runtime_log_dir', 'logs/runtime'):
            self.assertEqual(runtime_logs._directory(), BACKEND_DIR / 'logs/runtime')
        self.assertEqual(runtime_logs._directory(), self.root)
