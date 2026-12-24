import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException
from sqlalchemy import select

import test_api
import test_growth
from app.config import settings
from app.models import ResourcePhrase, User, WorkVideo
from app.services import resource_phrase_service as service


class PhraseUnitTests(unittest.TestCase):
    def test_extract_full_text_and_reject_ambiguous_values(self):
        code = 'a' * 24
        for text in [f'BTT-{code}', f'【复制此完整内容到简介中粘贴自动获取 BTT-{code}】']:
            self.assertEqual(service.extract_code(text), code)
        for text in ['', 'a' * 24, f'BTT-{code}a', f'xBTT-{code}', f'BTT-{code} BTT-{code}']:
            with self.assertRaises(HTTPException):
                service.extract_code(text)

    def test_persistent_key_and_encrypted_round_trip(self):
        with TemporaryDirectory() as directory, patch.object(settings, 'runtime_log_dir', str(Path(directory) / 'runtime')), patch.object(settings, 'resource_link_key', ''):
            url = 'https://example.com/toy?entry=private'
            encrypted = service.cipher(create=True).encrypt(url.encode()).decode()
            self.assertNotIn(url, encrypted)
            self.assertEqual(service.reveal(SimpleNamespace(encrypted_url=encrypted)), url)
            self.assertTrue((Path(directory) / 'resource-links.key').exists())
            with patch.object(settings, 'resource_link_key', Fernet.generate_key().decode()):
                with self.assertRaises(HTTPException) as caught:
                    service.reveal(SimpleNamespace(encrypted_url=encrypted))
                self.assertEqual(caught.exception.status_code, 503)

    def test_missing_and_invalid_keys_fail_closed(self):
        with TemporaryDirectory() as directory, patch.object(settings, 'runtime_log_dir', str(Path(directory) / 'runtime')), patch.object(settings, 'resource_link_key', ''):
            with self.assertRaises(HTTPException):
                service.cipher()
            self.assertFalse((Path(directory) / 'resource-links.key').exists())
        with patch.object(settings, 'resource_link_key', 'invalid'):
            with self.assertRaises(HTTPException):
                service.cipher(create=True)

    def test_destination_validation(self):
        self.assertEqual(service.validate_url('https://example.com/toy?source=app#page'), 'https://example.com/toy?source=app#page')
        for value in ['javascript:alert(1)', '//example.com', 'https://user:pass@example.com', 'https://example.com:bad', 'https://example.com/\nnext', 'https://example.com\\evil']:
            with self.assertRaises(HTTPException):
                service.validate_url(value)


class PhraseApiTests(unittest.IsolatedAsyncioTestCase):
    setUpClass = classmethod(test_api.DatabaseApiTests.setUpClass.__func__)
    tearDownClass = classmethod(test_api.DatabaseApiTests.tearDownClass.__func__)
    create_creator = test_api.DatabaseApiTests.create_creator
    create_video = test_api.DatabaseApiTests.create_video
    resource = test_growth.GrowthTests.resource

    async def asyncSetUp(self):
        await test_api.DatabaseApiTests.asyncSetUp(self)
        self.key_patch = patch.object(settings, 'resource_link_key', Fernet.generate_key().decode())
        self.key_patch.start()

    async def asyncTearDown(self):
        self.key_patch.stop()
        await test_api.DatabaseApiTests.asyncTearDown(self)

    async def test_generate_resolve_and_old_entry_compatibility(self):
        creator, video = await self.resource()
        endpoint = f'/api/work/videos/{video["id"]}/resource-phrase'
        response = await self.client.post(endpoint)
        self.assertEqual(response.status_code, 200, response.text)
        phrase = response.json()['text']
        self.assertNotIn('https://', phrase)
        self.assertEqual((await self.client.post(endpoint)).json()['text'], phrase)
        self.assertEqual((await self.admin_client.post(endpoint)).status_code, 404)
        resolved = await self.client.post('/api/public/resource-phrases/resolve', json={'text': phrase})
        self.assertEqual(resolved.status_code, 200, resolved.text)
        data = resolved.json()
        self.assertEqual(data['title'], video['title'])
        self.assertTrue(data['url'].startswith(creator['toy_url'] + '&entry='))
        self.assertEqual(resolved.headers['cache-control'], 'no-store')
        page = await self.client.get('/api/public/entry', params={'entry': data['entry']})
        self.assertEqual(page.status_code, 200, page.text)
        old = await self.client.post(f'/api/work/videos/{video["id"]}/resource-link')
        self.assertEqual(old.json()['url'], data['url'])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=test_api.app), base_url='http://test',
                                     headers={'X-Requested-With': 'BilibiliToyTools'}) as visitor:
            public = await visitor.post('/api/public/resource-phrases/resolve', json={'text': phrase})
            self.assertEqual(public.status_code, 200, public.text)
            for field in ('entry', 'title', 'url', 'video_id'):
                self.assertEqual(public.json()[field], data[field])
            self.assertEqual((await visitor.post(endpoint)).status_code, 401)
        async with self.factory() as db:
            row = await db.scalar(select(ResourcePhrase).where(ResourcePhrase.video_id == video['id']))
            self.assertNotIn('https://', row.encrypted_url)
            self.assertEqual(service.reveal(row), data['url'])

    async def test_unlock_required_and_bound(self):
        creator, video = await self.resource()
        other = await self.create_video(creator, 'work')
        phrase = (await self.client.post(f'/api/work/videos/{video["id"]}/resource-phrase')).json()['text']
        path = '/api/public/resource-phrases/resolve'
        mismatch = await self.client.post(path, json={'text': phrase, 'video_id': other['id']})
        self.assertEqual(mismatch.status_code, 409)
        result = (await self.client.post(path, json={'text': phrase, 'video_id': video['id']})).json()
        token = result['unlock_token']
        async def claim(target, **extra):
            return await self.client.post(f'/api/public/videos/{target["id"]}/claim', json={
                'uid': creator['uid'], 'bvid': target['bvid'], 'followed': True, 'liked': True,
                'coined': True, 'favorited': True, **extra})
        self.assertEqual((await claim(video)).status_code, 403)
        self.assertEqual((await claim(video, unlock_token='invalid')).status_code, 403)
        self.assertEqual((await claim(other, unlock_token=token)).status_code, 403)
        expired = service.cipher().encrypt_at_time(f'resource-unlock:{video["id"]}'.encode(), 1).decode()
        self.assertEqual((await claim(video, unlock_token=expired)).status_code, 403)
        self.assertEqual((await claim(video, unlock_token=token)).status_code, 200)

    async def test_invalid_deleted_and_disabled_owner(self):
        _, video = await self.resource()
        phrase = (await self.client.post(f'/api/work/videos/{video["id"]}/resource-phrase')).json()['text']
        path = '/api/public/resource-phrases/resolve'
        for text, status in [('broken', 422), ('BTT-' + 'z' * 24, 404), (phrase + phrase, 422), ('a' * 4097, 422)]:
            self.assertEqual((await self.client.post(path, json={'text': text})).status_code, status)
        async with self.factory() as db:
            resource = await db.get(WorkVideo, video['id'])
            owner = await db.get(User, resource.user_id)
            owner.enabled = False
            await db.commit()
        self.assertEqual((await self.admin_client.post(path, json={'text': phrase})).status_code, 404)
        async with self.factory() as db:
            resource = await db.get(WorkVideo, video['id'])
            await db.delete(resource)
            await db.commit()
            self.assertIsNone(await db.scalar(select(ResourcePhrase).where(ResourcePhrase.code == service.extract_code(phrase))))
        self.assertEqual((await self.admin_client.post(path, json={'text': phrase})).status_code, 404)

    async def test_concurrent_generation_and_entry_update(self):
        creator, video = await self.resource()
        endpoint = f'/api/work/videos/{video["id"]}/resource-phrase'
        responses = await asyncio.gather(self.client.post(endpoint), self.client.post(endpoint))
        for response in responses:
            self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(responses[0].json(), responses[1].json())
        phrase = responses[0].json()['text']
        response = await self.client.put(f'/api/work/creators/{creator["id"]}', json={
            'version': creator['version'], 'name': creator['name'], 'toy_url': 'https://example.com/new-toy'})
        self.assertEqual(response.status_code, 200, response.text)
        path = '/api/public/resource-phrases/resolve'
        self.assertEqual((await self.client.post(path, json={'text': phrase})).status_code, 404)
        self.assertEqual((await self.client.post(endpoint)).json()['text'], phrase)
        result = await self.client.post(path, json={'text': phrase})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()['url'].startswith('https://example.com/new-toy?entry='))

    async def test_phrase_requests_never_log_bodies_even_in_detailed_mode(self):
        _, video = await self.resource()
        with patch('app.services.runtime_logs.details_enabled', return_value=True), patch('app.services.runtime_logs.log_http') as logged:
            created = await self.client.post(f'/api/work/videos/{video["id"]}/resource-phrase')
            self.assertEqual(created.status_code, 200, created.text)
            phrase = created.json()['text']
            resolved = await self.client.post('/api/public/resource-phrases/resolve', json={'text': phrase})
            self.assertEqual(resolved.status_code, 200, resolved.text)
            invalid = await self.client.post('/api/public/resource-phrases/resolve', json={'text': phrase, 'extra': 'private-input'})
            self.assertEqual(invalid.status_code, 422)
            logs = [call.args[0] for call in logged.call_args_list]
            self.assertEqual(len(logs), 3)
            for entry in logs:
                self.assertFalse(entry['detailed_logging'])
                self.assertNotIn('request_body', entry)
                self.assertNotIn('response_body', entry)
            content = json.dumps(logs)
            for private in [phrase, resolved.json()['url'], 'private-input']:
                self.assertNotIn(private, content)


if __name__ == '__main__':
    unittest.main()
