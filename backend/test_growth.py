import asyncio
import random
import unittest
from uuid import uuid4
from unittest.mock import patch

import test_api
from app.services import bili_service, runtime_logs


class GrowthTests(unittest.IsolatedAsyncioTestCase):
    setUpClass = classmethod(test_api.DatabaseApiTests.setUpClass.__func__)
    tearDownClass = classmethod(test_api.DatabaseApiTests.tearDownClass.__func__)
    async def asyncSetUp(self):
        from cryptography.fernet import Fernet
        from app.services import resource_phrase_service as phrases
        await test_api.DatabaseApiTests.asyncSetUp(self)
        self.enterContext(patch.object(phrases.settings, 'resource_link_key', Fernet.generate_key().decode()))
        # Analytics fixtures start after successful phrase verification.
        post = self.client.post

        async def post_with_unlock(path, **kwargs):
            if str(path).endswith('/claim') and 'json' in kwargs:
                kwargs['json'] = {**kwargs['json'], 'unlock_token': phrases.issue_unlock(path.split('/')[-2])}
            return await post(path, **kwargs)

        self.client.post = post_with_unlock

    asyncTearDown = test_api.DatabaseApiTests.asyncTearDown
    create_creator = test_api.DatabaseApiTests.create_creator
    create_video = test_api.DatabaseApiTests.create_video
    switch_user = test_api.DatabaseApiTests.switch_user

    async def resource(self):
        creator = await self.create_creator('work')
        response = await self.client.put(f"/api/work/creators/{creator['id']}", json={
            'version': creator['version'], 'name': creator['name'],
            'toy_url': f"https://example.com/toy/{creator['uid']}?source=app"})
        self.assertEqual(response.status_code, 200, response.text)
        creator = response.json()
        video = await self.create_video(creator, 'work')
        response = await self.client.post(f'/api/work/videos/{video["id"]}/tasks', json={'kind': 'cloud_drive', 'title': 'File'})
        self.assertEqual(response.status_code, 200, response.text)
        return creator, video

    async def test_legacy_download_and_copy_link_to_unique_claim_and_retry_once(self):
        creator, video = await self.resource()
        visitor = str(uuid4())
        claim_payload = {'uid': creator['uid'], 'bvid': video['bvid'], 'visitor_id': visitor,
            'event_id': str(uuid4()), 'followed': True, 'liked': True, 'coined': True, 'favorited': True}
        path = f'/api/public/videos/{video["id"]}'
        claim = await self.client.post(path + '/claim', json=claim_payload)
        self.assertEqual(claim.status_code, 200, claim.text)
        for event in ('download_click', 'prompt_copy'):
            payload = {'event': event, 'visitor_id': visitor, 'event_id': str(uuid4()), 'device': 'pc'}
            first = await self.client.post(path + '/events', json=payload)
            self.assertEqual(first.status_code, 200, first.text)
            retry = await self.client.post(path + '/events', json=payload)
            self.assertEqual(retry.status_code, 200, retry.text)
            self.assertTrue(retry.json()['duplicate'])
            details = (await self.client.get('/api/work/analytics/events', params={'video_id': video['id'], 'event': event})).json()['items']
            self.assertEqual(details[0]['claim_id'], claim_payload['event_id'])
        stats = (await self.client.get('/api/work/analytics', params={'video_id': video['id']})).json()
        for event in ('download_click', 'prompt_copy'):
            self.assertEqual(stats['totals'][event]['count'], 1)
            self.assertEqual(stats['claim_cohort']['stages'][event], 1)
        second_claim = {**claim_payload, 'event_id': str(uuid4())}
        self.assertEqual((await self.client.post(path + '/claim', json=second_claim)).status_code, 200)
        payload = {'event': 'download_click', 'visitor_id': visitor, 'event_id': str(uuid4()), 'device': 'pc'}
        self.assertEqual((await self.client.post(path + '/events', json=payload)).status_code, 200)
        details = (await self.client.get('/api/work/analytics/events', params={'video_id': video['id'], 'event': 'download_click'})).json()['items']
        self.assertIsNone(details[0]['claim_id'])
        unrelated = {**payload, 'visitor_id': str(uuid4()), 'event_id': str(uuid4())}
        self.assertEqual((await self.client.post(path + '/events', json=unrelated)).status_code, 200)
        details = (await self.client.get('/api/work/analytics/events', params={'video_id': video['id'], 'event': 'download_click'})).json()['items']
        self.assertIsNone(details[0]['claim_id'])

    async def test_timestamp_event_details_filters_pagination_and_isolation(self):
        from datetime import datetime, timezone, timedelta
        from app.models import WorkVideo
        from app.services import growth_service as growth
        from uuid import UUID
        creator, video = await self.resource()
        when = (datetime.now(timezone.utc) - timedelta(seconds=1)).replace(microsecond=123456)
        async with self.factory() as db:
            row = await db.get(WorkVideo, UUID(video['id']))
            with patch.object(growth, 'utcnow', return_value=when):
                for event in ('claim_success', 'claim_success', 'page_view'):
                    await growth.record_event(db, row, event)
            await db.commit()
        path = '/api/work/analytics/events'
        params = {'event': 'claim_success', 'video_id': video['id'], 'creator_id': creator['id'], 'limit': 1}
        first = (await self.client.get(path, params=params)).json()
        self.assertTrue(first['has_more'])
        item = first['items'][0]
        self.assertEqual(datetime.fromisoformat(item['timestamp']), when)
        self.assertEqual(item['bvid'], video['bvid'])
        self.assertEqual(item['title'], video['title'])
        self.assertEqual(item['event'], 'claim_success')
        self.assertNotIn('visitor_hash', item)
        second = (await self.client.get(path, params={**params, 'offset': 1})).json()
        self.assertFalse(second['has_more'])
        self.assertNotEqual(second['items'][0]['event_id'], item['event_id'])
        empty = (await self.client.get(path, params={'video_id': str(uuid4())})).json()
        self.assertEqual(empty['items'], [])
        for invalid in ({'event': 'invalid'}, {'offset': -1}, {'limit': 201}, {'days': 2}):
            self.assertEqual((await self.client.get(path, params=invalid)).status_code, 422)
        await self.switch_user()
        self.assertEqual((await self.client.get(path)).json()['items'], [])

    async def test_event_sources_snapshot_cursor_and_failure_reason(self):
        from datetime import timedelta
        from uuid import UUID
        from app.models import WorkVideo
        from app.services import growth_service as growth
        _, video = await self.resource()
        async with self.factory() as db:
            row = await db.get(WorkVideo, UUID(video['id']))
            original_title = row.title
            for i in range(3):
                with patch.object(growth, 'utcnow', return_value=growth.utcnow() - timedelta(seconds=10 - i)):
                    await growth.record_event(db, row, 'video_view')
            await growth.record_event(db, row, 'claim_success', source='test')
            row.title = 'Changed title'
            await db.commit()
        path = '/api/work/analytics/events'
        first = (await self.client.get(path, params={'limit': 1})).json()
        self.assertEqual(first['items'][0]['title'], original_title)
        self.assertEqual(first['items'][0]['source'], 'production')
        async with self.factory() as db:
            row = await db.get(WorkVideo, UUID(video['id']))
            await growth.record_event(db, row, 'video_view')
            await db.commit()
        cursor = first['next_cursor']
        second = (await self.client.get(path, params={'limit': 2, 'end': first['cutoff'],
            'before_time': cursor['time'], 'before_id': cursor['id']})).json()
        self.assertEqual(len(second['items']), 2)
        self.assertNotIn(first['items'][0]['event_id'], {r['event_id'] for r in second['items']})
        self.assertFalse(second['has_more'])
        self.assertEqual((await self.client.get('/api/work/analytics')).json()['totals']['claim_success']['count'], 0)
        self.assertEqual((await self.client.get('/api/work/analytics?source=test')).json()['totals']['claim_success']['count'], 1)
        event = {'event': 'claim_failed', 'event_id': str(uuid4()), 'visitor_id': str(uuid4()),
                 'device': 'pc', 'reason': 'requirements_unmet'}
        response = await self.client.post(f'/api/public/videos/{video["id"]}/events', json=event)
        self.assertEqual(response.status_code, 200, response.text)
        failures = (await self.client.get('/api/work/analytics')).json()['failures']
        self.assertEqual(failures, [{'reason': 'requirements_unmet', 'count': 1}])
        for invalid in ({'start': '2026-01-01T00:00:00'}, {'before_id': str(uuid4())},
                        {'start': '2020-01-01T00:00:00+08:00'}):
            self.assertEqual((await self.client.get(path, params=invalid)).status_code, 422)

    async def test_claim_context_keeps_same_visitor_across_unlock_and_skill(self):
        from uuid import UUID
        from app.models import AnalyticsEvent
        from sqlalchemy import select
        creator, video = await self.resource()
        with patch('app.config.settings.skill_signing_secret', 's' * 32), patch('app.config.settings.skill_public_origin', 'http://testserver'):
            task = (await self.client.post(f'/api/work/videos/{video["id"]}/tasks', json={
                'kind': 'qwen_office', 'title': 'Context', 'instruction': 'Context instructions'})).json()
            config = (await self.client.get('/api/work/qwen-config')).json()
            await self.client.put('/api/work/qwen-config', json={**config, 'enabled': True,
                'two_step_unlock': True, 'download_url': 'https://example.com/download'})
            context = {'visitor_id': str(uuid4()), 'event_id': str(uuid4()), 'device': 'mobile', 'channel': 'test-channel'}
            claim = await self.client.post(f'/api/public/videos/{video["id"]}/claim', json={
                **context, 'uid': creator['uid'], 'bvid': video['bvid'], 'followed': True,
                'liked': True, 'coined': True, 'favorited': True})
            self.assertEqual(claim.status_code, 200, claim.text)
            unlocked = await self.client.post(f'/api/public/videos/{video["id"]}/tasks/{task["id"]}/download-click',
                json={'claim_token': claim.json()['claim_token']})
            self.assertEqual(unlocked.status_code, 200, unlocked.text)
            response = await self.client.get(unlocked.json()['skill_url'], headers={
                'traceparent': '00-' + '1' * 32 + '-' + '2' * 16 + '-01',
                'b3': '1' * 32 + '-' + '2' * 16 + '-1'})
            self.assertEqual(response.status_code, 200)
            async with self.factory() as db:
                events = (await db.scalars(select(AnalyticsEvent).where(
                    AnalyticsEvent.video_id == UUID(video['id'])))).all()
                linked = [e for e in events if e.event in ('claim_success', 'prompt_unlock', 'skill_read')]
                self.assertEqual(len(linked), 3)
                self.assertEqual(len({e.visitor_hash for e in linked}), 1)
                self.assertTrue(linked[0].visitor_hash)
                self.assertEqual({e.claim_id for e in linked}, {UUID(context['event_id'])})
                self.assertEqual({e.device for e in linked}, {'mobile'})
            stats = (await self.client.get('/api/work/analytics')).json()
            self.assertEqual(stats['claim_cohort']['stages']['skill_read'], 1)
            self.assertEqual(stats['claim_cohort']['stages']['prompt_unlock'], 1)
            self.assertEqual(stats['repeat_claims'], {'resource_visitors': 1, 'repeat_events': 0, 'unknown_events': 0})
            self.assertEqual(stats['channels'], [{'channel': 'test-channel', 'views': 0, 'claims': 1}])
            self.assertEqual(sum(r['count'] for r in stats['hourly'] if r['event'] == 'claim_success'), 1)
            copied = {'event': 'prompt_copy', 'visitor_id': context['visitor_id'], 'event_id': str(uuid4()),
                'device': 'mobile', 'claim_id': context['event_id'], 'task_id': task['id']}
            self.assertEqual((await self.client.post(f'/api/public/videos/{video["id"]}/events', json=copied)).status_code, 200)
            forged = {**copied, 'event_id': str(uuid4()), 'visitor_id': str(uuid4())}
            self.assertEqual((await self.client.post(f'/api/public/videos/{video["id"]}/events', json=forged)).status_code, 422)

    async def test_analytics_migration_merges_populated_sources_on_downgrade(self):
        import os
        import subprocess
        import sys
        from pathlib import Path
        from uuid import UUID
        from sqlalchemy import text
        from app.models import WorkVideo
        from app.services import growth_service as growth
        _, video = await self.resource()
        visitor = uuid4()
        async with self.factory() as db:
            row = await db.get(WorkVideo, UUID(video['id']))
            await growth.record_event(db, row, 'video_view', visitor, source='production')
            await growth.record_event(db, row, 'video_view', visitor, source='test')
            await db.commit()
        await self.engine.dispose()
        environment = {**os.environ, 'DB_HOST': self.host, 'POSTGRES_DB': self.database}
        async def migrate(*args):
            return await asyncio.to_thread(subprocess.run, [sys.executable, '-m', 'alembic', *args],
                cwd=Path(__file__).parent, env=environment, capture_output=True, text=True)
        try:
            down = await migrate('downgrade', '0024_proxy_sub_count')
            self.assertEqual(down.returncode, 0, down.stdout + down.stderr)
            async with self.factory() as db:
                row = (await db.execute(text("SELECT count, visitors FROM analytics_daily WHERE video_id=:video AND event='video_view' AND dimension=''"), {'video': UUID(video['id'])})).one()
                self.assertEqual(tuple(row), (2, 1))
        finally:
            await self.engine.dispose()
            up = await migrate('upgrade', 'head')
            self.assertEqual(up.returncode, 0, up.stdout + up.stderr)

    def test_public_thumbnails(self):
        from app.services.public_images import thumbnail

        image = 'http://i0.hdslb.com/bfs/archive/example.jpg'
        self.assertEqual(thumbnail(image), 'https://i0.hdslb.com/bfs/archive/example.jpg@480w_270h_1c_75q.webp')
        self.assertIn('@128w_128h', thumbnail(image, avatar=True))
        self.assertEqual(thumbnail(image + '?signed=1'), image + '?signed=1')
        self.assertEqual(thumbnail(thumbnail(image)), thumbnail(image))

    async def test_entry_stream(self):
        import json

        _, video = await self.resource()
        link = await self.client.post(f'/api/work/videos/{video["id"]}/resource-link')
        params = {'entry': link.json()['url'].split('entry=')[1]}
        original = (await self.client.get('/api/public/entry', params=params)).json()
        response = await self.client.get('/api/public/entry', params=params,
                                         headers={'Accept': 'application/x-ndjson'})
        self.assertEqual(response.headers['x-accel-buffering'], 'no')
        frames = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual([frame['type'] for frame in frames], ['header', 'page', 'video', 'done'])
        self.assertEqual(frames[0]['source_video'], original['source_video'])
        self.assertEqual(frames[2]['video'], original['videos'][0])

    async def test_events_claims_and_isolation(self):
        creator, video = await self.resource()
        path = f'/api/public/videos/{video["id"]}'
        visitor = str(uuid4())
        event = {'event': 'page_view', 'visitor_id': visitor, 'event_id': str(uuid4()), 'device': 'pc'}
        responses = await asyncio.gather(*[self.client.post(path + '/events', json=event) for _ in range(3)])
        self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
        claim = {'uid': creator['uid'], 'bvid': video['bvid'], 'followed': True, 'liked': True, 'coined': True,
                 'favorited': True, 'visitor_id': visitor, 'event_id': str(uuid4()), 'device': 'pc', 'toy_open_id': 'private-user'}
        with patch('app.config.settings.analytics_secret', 'test-secret-at-least-32-characters'):
            responses = await asyncio.gather(*[self.client.post(path + '/claim', json=claim) for _ in range(3)])
            self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
            self.assertTrue(all(r.json()['triple_count'] == 1 for r in responses))
            claim['event_id'] = str(uuid4())
            claim['is_author'] = True
            response = await self.client.post(path + '/claim', json=claim)
            self.assertIsNone(response.json()['triple_count'])
        response = await self.client.get('/api/work/analytics?days=7')
        self.assertEqual(response.status_code, 200, response.text)
        stats = response.json()
        self.assertEqual(stats['totals']['page_view'], {'count': 1, 'visitors': 1})
        self.assertEqual(stats['totals']['claim_success']['count'], 2)
        self.assertEqual(stats['triple_total'], 1)
        self.assertEqual(stats['triple_users'], 1)
        event['event'] = 'claim_success'
        self.assertEqual((await self.client.post(path + '/events', json=event)).status_code, 422)
        await self.switch_user()
        self.assertEqual((await self.client.get('/api/work/analytics')).json()['totals']['claim_success']['count'], 0)

    async def test_public_resource_pagination_and_search(self):
        creator, video = await self.resource()
        second = await self.create_video(creator, 'work')
        response = await self.client.post(f'/api/work/videos/{second["id"]}/tasks', json={'kind': 'cloud_drive', 'title': 'Second'})
        self.assertEqual(response.status_code, 200, response.text)
        entry = (await self.client.post(f'/api/work/videos/{video["id"]}/resource-link')).json()['url'].split('entry=')[1]
        pages = []
        for page in [1, 2]:
            response = await self.client.get('/api/public/entry', params={'entry': entry, 'page': page, 'page_size': 1})
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            self.assertEqual(data['total'], 2)
            self.assertEqual(data['source_video']['id'], video['id'])
            self.assertEqual(len(data['videos']), 1)
            pages.append(data['videos'][0]['id'])
        self.assertEqual(set(pages), {video['id'], second['id']})
        result = (await self.client.get('/api/public/entry', params={'entry': entry, 'search': second['bvid'], 'page_size': 1})).json()
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['videos'][0]['id'], second['id'])
        self.assertEqual(result['all_total'], 2)

    async def test_recommendations_validation_and_public_scope(self):
        creator, video = await self.resource()
        other, other_video = await self.resource()
        entry = (await self.client.post(f'/api/work/videos/{video["id"]}/resource-link')).json()['url'].split('entry=')[1]
        payload = {'name': 'Shared', 'enabled': True, 'creator_ids': [creator['id'], other['id']], 'count': 6,
                   'rules': [{'kind': 'latest', 'probability': 100, 'limit': 10, 'days': 7, 'items': []}]}
        invalid = {**payload, 'rules': [{**payload['rules'][0], 'probability': 99}]}
        self.assertEqual((await self.client.post('/api/work/recommendations', json=invalid)).status_code, 422)
        response = await self.client.post('/api/work/recommendations', json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        scheme = response.json()
        self.assertEqual((await self.client.post('/api/work/recommendations', json=payload)).status_code, 409)
        result = await self.client.get(f'/api/public/entry/{entry}/recommendations?placement=library')
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual([i['video_id'] for i in result.json()['items']], [video['id']])
        empty = await self.client.get(f'/api/public/entry/{entry}/recommendations?placement=claim&exclude_video_id={video["id"]}')
        self.assertEqual(empty.json()['items'], [])

        # A specified pool containing only the current resource must still
        # recommend the author's other claimable resources after exclusion.
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from app.services import growth_service as growth
        creator_row = SimpleNamespace(id=uuid4(), user_id=uuid4())
        current = SimpleNamespace(id=uuid4(), creator_id=creator_row.id, bvid='BV1234567890', title='Current', cover_url='')
        other_resource = SimpleNamespace(id=uuid4(), creator_id=creator_row.id, bvid='BV1234567891', title='Other', cover_url='',
                                         description='', published_at=None, views=0, duration=0, categories=[])
        rule = {'kind': 'selected', 'probability': 100, 'limit': 10,
                'items': [{'video_id': str(current.id), 'weight': 1}]}
        db = SimpleNamespace(scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [])))
        for configured in (rule, {**rule, 'quota': 3}):
            with patch.object(growth, 'resource_videos', new=AsyncMock(return_value=[current, other_resource])):
                recommendations = await growth.recommend(db, creator_row, SimpleNamespace(count=3, allow_cross_creator=False, rules=[configured]), current.id)
            self.assertEqual([item['video_id'] for item in recommendations], [str(other_resource.id)])
            self.assertEqual(recommendations[0]['rule'], 'latest')
        self.assertEqual((await self.client.delete(f'/api/work/recommendations/{scheme["id"]}?version=99')).status_code, 409)
        await self.switch_user()
        self.assertEqual((await self.client.get('/api/work/recommendations')).json()['items'], [])
        self.assertEqual((await self.client.put(f'/api/work/recommendations/{scheme["id"]}', json={**payload, 'version': 1})).status_code, 404)

    async def test_batch_preview_and_no_overwrite(self):
        creator, video = await self.resource()
        new_bvid = 'BV' + uuid4().hex[:10]
        async def upstream(path, params):
            if path.endswith('/card'):
                return {'card': {'mid': creator['uid'], 'name': 'Remote author', 'fans': 12}}
            return {'bvid': params['bvid'], 'owner': {'mid': creator['uid'], 'name': 'Remote author'}, 'title': 'Remote title', 'pic': '', 'duration': 10,
                    'tname': 'Tech', 'stat': {'view': 0, 'like': 0}, 'pubdate': 1797033600}
        with patch.object(bili_service, 'fetch_data', side_effect=upstream):
            response = await self.client.post('/api/work/videos/batch-preview', json={'text': f'{new_bvid} {video["bvid"]} {new_bvid}'})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['total'], 2)
            self.assertEqual((await self.client.get('/api/work/videos')).json()['total'], 1)
            response = await self.client.post('/api/work/videos/batch-import', json={'bvids': [new_bvid, video['bvid']]})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual([i['status'] for i in response.json()['items']], ['imported', 'exists'])
        existing = (await self.client.get(f'/api/work/videos/{video["id"]}')).json()
        self.assertEqual(existing['title'], 'Video')

    async def test_pure_sampling_empty_pool(self):
        from app.services.growth_service import sample_recommendations
        rules = [{'kind': 'hot', 'probability': 90}, {'kind': 'latest', 'probability': 10}]
        self.assertEqual(sample_recommendations(rules, [[], []], 6, random.Random(1)), [])
        pools = [[], [{'video_id': 'one'}, {'video_id': 'two'}]]
        result = sample_recommendations(rules, pools, 6, random.Random(1))
        self.assertEqual({i['video_id'] for i in result}, {'one', 'two'})

    async def test_batch_failure_isolated(self):
        creator, video = await self.resource()
        missing = 'BV' + uuid4().hex[:10]
        with patch.object(bili_service, 'read_video_with_creator', side_effect=RuntimeError('network down')):
            response = await self.client.post('/api/work/videos/batch-import', json={'bvids': [missing, video['bvid']]})
        self.assertEqual([i['status'] for i in response.json()['items']], ['error', 'exists'])

    async def test_reused_event_wrong_video_rejected(self):
        _, first = await self.resource()
        _, second = await self.resource()
        event = {'event': 'page_view', 'visitor_id': str(uuid4()), 'event_id': str(uuid4()), 'device': 'mobile'}
        self.assertEqual((await self.client.post(f'/api/public/videos/{first["id"]}/events', json=event)).status_code, 200)
        self.assertEqual((await self.client.post(f'/api/public/videos/{second["id"]}/events', json=event)).status_code, 409)
        self.assertEqual((await self.client.get('/api/work/analytics?days=2')).status_code, 422)

    async def test_cumulative_identity_and_missing_identity(self):
        creator, first = await self.resource()
        second = await self.create_video(creator, 'work')
        await self.client.post(f'/api/work/videos/{second["id"]}/tasks', json={'kind': 'cloud_drive', 'title': 'Second'})
        payload = {'uid': creator['uid'], 'followed': True, 'liked': True, 'coined': True, 'favorited': True,
                   'visitor_id': str(uuid4()), 'toy_open_id': 'same-toy-identity'}
        with patch('app.config.settings.analytics_secret', 'test-secret-at-least-32-characters'):
            for count, video in enumerate((first, second), 1):
                response = await self.client.post(f'/api/public/videos/{video["id"]}/claim',
                    json={**payload, 'bvid': video['bvid'], 'event_id': str(uuid4())})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()['triple_count'], count)
            response = await self.client.post(f'/api/public/videos/{first["id"]}/claim',
                json={**payload, 'bvid': first['bvid'], 'event_id': str(uuid4())})
            self.assertEqual(response.json()['triple_count'], 2)
            payload.pop('toy_open_id')
            response = await self.client.post(f'/api/public/videos/{first["id"]}/claim', json={**payload, 'bvid': first['bvid']})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertFalse(response.json()['identity_available'])
            self.assertIsNone(response.json()['triple_count'])
        entry = (await self.client.post(f'/api/work/videos/{first["id"]}/resource-link')).json()['url'].split('entry=')[1]
        ranking = (await self.client.get(f'/api/public/entry/{entry}/ranking')).json()['items']
        self.assertEqual({item['video_id'] for item in ranking}, {first['id'], second['id']})
        self.assertEqual({item['video_id']: item['claims'] for item in ranking}, {first['id']: 1, second['id']: 1})

    async def test_full_public_funnel_commits_all_eight_events(self):
        creator, video = await self.resource()
        task = (await self.client.post(f'/api/work/videos/{video["id"]}/tasks', json={
            'kind': 'qwen_office', 'title': 'Skill', 'instruction': 'Test instructions'})).json()
        path = f'/api/public/videos/{video["id"]}'
        visitor = str(uuid4())
        headers = {'traceparent': '00-' + '1' * 32 + '-' + '2' * 16 + '-01',
                   'b3': '1' * 32 + '-' + '2' * 16 + '-1'}
        with patch('app.config.settings.skill_signing_secret', 'test-secret-at-least-32-characters'), patch('app.config.settings.skill_public_origin', 'http://testserver'):
            config = (await self.client.get('/api/work/qwen-config')).json()
            response = await self.client.put('/api/work/qwen-config', json={**config,
                'enabled': True, 'two_step_unlock': True, 'download_url': 'https://example.com/download'})
            self.assertEqual(response.status_code, 200, response.text)
            for event in ('page_view', 'claim_open', 'eligibility_pass', 'download_click', 'prompt_copy'):
                response = await self.client.post(path + '/events', json={
                    'event': event, 'visitor_id': visitor, 'event_id': str(uuid4()), 'device': 'pc'})
                self.assertEqual(response.status_code, 200, response.text)
            response = await self.client.post(path + '/claim', json={
                'uid': creator['uid'], 'bvid': video['bvid'], 'followed': True, 'liked': True,
                'coined': True, 'favorited': True, 'visitor_id': visitor, 'event_id': str(uuid4())})
            self.assertEqual(response.status_code, 200, response.text)
            response = await self.client.post(path + f'/tasks/{task["id"]}/download-click',
                json={'claim_token': response.json()['claim_token']})
            self.assertEqual(response.status_code, 200, response.text)
            url = response.json()['skill_url']
            self.assertEqual((await self.client.head(url, headers=headers)).status_code, 200)
            self.assertEqual((await self.client.get('/api/work/analytics')).json()['totals']['skill_read']['count'], 0)
            response = await self.client.get(url, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIn('Test instructions', response.text)
        totals = (await self.client.get('/api/work/analytics')).json()['totals']
        for event in ('page_view', 'claim_open', 'eligibility_pass', 'claim_success', 'download_click',
                      'prompt_unlock', 'prompt_copy', 'skill_read'):
            self.assertEqual(totals[event]['count'], 1, event)

    async def test_skill_analytics_failure_preserves_content(self):
        from app.api.routes import claim_video_tasks
        from app.models import WorkVideo
        from uuid import UUID
        _, video = await self.resource()
        task = (await self.client.post(f'/api/work/videos/{video["id"]}/tasks', json={
            'kind': 'qwen_office', 'title': 'Skill', 'instruction': 'Content must remain available'})).json()
        with patch('app.config.settings.skill_signing_secret', 'test-secret-at-least-32-characters'), patch('app.config.settings.skill_public_origin', 'http://testserver'):
            async with self.factory() as db:
                row = await db.get(WorkVideo, UUID(video['id']))
                result = await claim_video_tasks(row, db)
            skill = next(item for item in result['tasks'] if str(item['id']) == task['id'])
            with patch('app.services.growth_service.record_event', side_effect=RuntimeError('analytics unavailable')) as record_event:
                response = await self.client.get(skill['skill_url'], headers={
                    'traceparent': '00-' + '1' * 32 + '-' + '2' * 16 + '-01',
                    'b3': '1' * 32 + '-' + '2' * 16 + '-1'})
            record_event.assert_awaited_once()
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIn('Content must remain available', response.text)

    @patch('app.config.settings.analytics_secret', 'test-secret-at-least-32-characters')
    async def test_partial_triple_claim_only_returns_enabled_tasks(self):
        creator, video = await self.resource()
        path = f'/api/public/videos/{video["id"]}/claim'
        payload = {'uid': creator['uid'], 'bvid': video['bvid'], 'followed': True,
                   'liked': False, 'coined': False, 'favorited': False, 'toy_open_id': 'visitor'}
        self.assertEqual((await self.client.post(path, json=payload)).status_code, 422)
        task = await self.client.post(f'/api/work/videos/{video["id"]}/tasks', json={
            'kind': 'cloud_drive', 'title': 'Extra', 'skip_triple_check': True})
        self.assertTrue(task.json()['skip_triple_check'])
        payload.update(followed=False)
        result = (await self.client.post(path, json=payload)).json()
        self.assertEqual([t['title'] for t in result['tasks']], ['Extra'])
        self.assertNotIn('skip_triple_check', result['tasks'][0])
        self.assertFalse(result['triple_completed'])
        self.assertEqual(result['triple_count'], 0)
        payload.update(liked=True, coined=True, favorited=True)
        partial = (await self.client.post(path, json=payload)).json()
        self.assertEqual([t['title'] for t in partial['tasks']], ['Extra'])
        self.assertTrue(partial['triple_completed'])
        payload.update(followed=True)
        full = (await self.client.post(path, json=payload)).json()
        self.assertEqual(full['triple_count'], 1)
        self.assertEqual({t['title'] for t in full['tasks']}, {'File', 'Extra'})

    async def test_debug_claim_funnel_and_access_boundaries(self):
        import httpx
        from app.main import app
        creator, video = await self.resource()
        public_payload = {'uid': creator['uid'], 'bvid': video['bvid'], 'followed': True,
                          'liked': True, 'coined': True, 'favorited': False}
        self.assertEqual((await self.client.post(f'/api/public/videos/{video["id"]}/claim', json=public_payload)).status_code, 422)
        self.assertEqual((await self.client.post(f'/api/public/videos/{video["id"]}/claim', json={})).status_code, 422)
        task = (await self.client.post(f'/api/work/videos/{video["id"]}/tasks', json={
            'kind': 'qwen_office', 'title': 'Debug Skill', 'instruction': 'Debug instructions'})).json()
        path = f'/api/local-preview/videos/{video["id"]}/claim'
        context = {'visitor_id': str(uuid4()), 'event_id': str(uuid4()), 'device': 'pc'}
        headers = {'Origin': 'http://localhost:5174'}
        with patch('app.config.settings.debug', True), patch('app.config.settings.app_env', 'production'), patch('app.config.settings.local_resource_preview', False), patch('app.config.settings.skill_signing_secret', 's' * 32), patch('app.config.settings.skill_public_origin', 'http://testserver'):
            config = (await self.client.get('/api/work/qwen-config')).json()
            self.assertEqual((await self.client.put('/api/work/qwen-config', json={**config,
                'enabled': True, 'two_step_unlock': True, 'download_url': 'https://example.com/download'})).status_code, 200)
            for event in ('page_view', 'claim_open', 'download_click', 'prompt_copy'):
                response = await self.client.post(f'/api/local-preview/videos/{video["id"]}/events', json={
                    **context, 'event_id': str(uuid4()), 'event': event}, headers=headers)
                self.assertEqual(response.status_code, 200, response.text)
            result = await self.client.post(path, json=context, headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual((await self.client.post(path, json=context, headers=headers)).status_code, 200)
            self.assertFalse(result.json()['identity_available'])
            self.assertFalse(result.json()['triple_completed'])
            self.assertIsNone(result.json()['triple_count'])
            self.assertTrue(result.json()['claim_token'])
            result = await self.client.post(f'/api/local-preview/tasks/{task["id"]}/download-click', headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual((await self.client.get(result.json()['skill_url'], headers={
                'traceparent': '00-' + '1' * 32 + '-' + '2' * 16 + '-01',
                'b3': '1' * 32 + '-' + '2' * 16 + '-1'})).status_code, 200)
            totals = (await self.client.get('/api/work/analytics?source=test')).json()
            for event in ('page_view', 'claim_open', 'eligibility_pass', 'claim_success', 'download_click', 'prompt_unlock', 'prompt_copy', 'skill_read'):
                self.assertEqual(totals['totals'][event]['count'], 1, event)
            self.assertEqual(totals['triple_total'], 0)
            self.assertEqual((await self.client.post(path, json={**context, 'toy_open_id': 'forged'}, headers=headers)).status_code, 422)
            self.assertEqual((await self.client.post(path, json=context, headers={**headers, 'X-Forwarded-For': '127.0.0.1'})).status_code, 403)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=('203.0.113.1', 1234)), base_url='http://testserver', cookies=self.client.cookies, headers={'X-Requested-With': 'BilibiliToyTools', **headers}) as remote:
                self.assertEqual((await remote.post(path, json=context)).status_code, 403)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver', headers={'X-Requested-With': 'BilibiliToyTools', **headers}) as anonymous:
                self.assertEqual((await anonymous.post(path, json=context)).status_code, 401)
            await self.switch_user()
            self.assertEqual((await self.client.post(path, json=context, headers=headers)).status_code, 404)
        with patch('app.config.settings.debug', False), patch('app.config.settings.app_env', 'production'), patch('app.config.settings.local_resource_preview', False):
            self.assertEqual((await self.client.post(path, json=context, headers=headers)).status_code, 403)

    async def test_preview_skill_does_not_count(self):
        from app.api.routes import claim_video_tasks
        from app.models import WorkVideo
        creator = await self.create_creator('work')
        video = await self.create_video(creator, 'work')
        await self.client.post(f'/api/work/videos/{video["id"]}/tasks', json={
            'kind': 'qwen_office', 'title': 'Skill', 'instruction': 'Test instructions'})
        with patch('app.config.settings.skill_signing_secret', 'test-secret-at-least-32-characters'), patch('app.config.settings.skill_public_origin', 'http://testserver'):
            async with self.factory() as db:
                row = await db.get(WorkVideo, __import__('uuid').UUID(video['id']))
                result = await claim_video_tasks(row, db, local_preview=True)
            url = result['tasks'][0]['skill_url']
            trace = '1' * 32
            span = '2' * 16
            response = await self.client.get(url, headers={'traceparent': f'00-{trace}-{span}-01', 'b3': f'{trace}-{span}-1'})
            self.assertEqual(response.status_code, 200, response.text)
        stats = (await self.client.get('/api/work/analytics')).json()
        self.assertEqual(stats['totals']['skill_read']['count'], 0)
        self.assertEqual(stats['totals']['claim_success']['count'], 0)

    async def test_verified_click_attribution_and_retention(self):
        from uuid import UUID
        from sqlalchemy import delete
        from app.models import AnalyticsEvent
        creator, video = await self.resource()
        entry = (await self.client.post(f'/api/work/videos/{video["id"]}/resource-link')).json()['url'].split('entry=')[1]
        scheme = (await self.client.post('/api/work/recommendations', json={
            'name': 'Measured', 'enabled': True, 'creator_ids': [creator['id']], 'count': 1,
            'rules': [{'kind': 'latest', 'probability': 100, 'limit': 10, 'days': 7, 'items': []}]})).json()
        recommendation = (await self.client.get(f'/api/public/entry/{entry}/recommendations?placement=library')).json()
        self.assertTrue(recommendation.get('recommendation_token'))
        visitor = str(uuid4())
        path = f'/api/public/videos/{video["id"]}'
        event = {'event': 'recommendation_click', 'visitor_id': visitor, 'event_id': str(uuid4()),
                 'device': 'pc', 'scheme_id': scheme['id'], 'placement': 'library',
                 'recommendation_token': recommendation['recommendation_token']}
        forged = {**event, 'recommendation_token': 'forged'}
        self.assertEqual((await self.client.post(path + '/events', json=forged)).status_code, 422)
        self.assertEqual((await self.client.post(path + '/events', json={**event, 'placement': 'claim'})).status_code, 422)
        _, unrelated = await self.resource()
        self.assertEqual((await self.client.post(f'/api/public/videos/{unrelated["id"]}/events', json=event)).status_code, 422)
        impression = {**event, 'event': 'recommendation_impression', 'event_id': str(uuid4())}
        self.assertEqual((await self.client.post(path + '/events', json=impression)).status_code, 200)
        responses = await asyncio.gather(*[self.client.post(path + '/events', json=event) for _ in range(3)])
        self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
        claim = {'uid': creator['uid'], 'bvid': video['bvid'], 'followed': True, 'liked': True,
                 'coined': True, 'favorited': True, 'visitor_id': visitor, 'toy_open_id': 'private',
                 'event_id': str(uuid4()), 'device': 'pc'}
        self.assertEqual((await self.client.post(path + '/claim', json=claim)).status_code, 200)
        stats = (await self.client.get('/api/work/analytics')).json()
        effect = stats['recommendation_effects'][0]
        self.assertEqual(effect['scheme_id'], scheme['id'])
        self.assertEqual(effect['rule'], 'latest')
        self.assertEqual(effect['impressions'], 1)
        self.assertEqual(effect['clicks'], 1)
        self.assertEqual(effect['claims'], 1)
        async with self.factory() as db:
            await db.execute(delete(AnalyticsEvent).where(AnalyticsEvent.video_id == UUID(video['id'])))
            await db.commit()
        after = (await self.client.get('/api/work/analytics')).json()
        for field in ('totals', 'daily', 'ranking', 'recommendation_effects', 'triple_users', 'triple_total'):
            self.assertEqual(after[field], stats[field], field)
        self.assertEqual(after['hourly'], [])

    async def test_daily_uv_is_concurrent_and_event_count_idempotent(self):
        _, video = await self.resource()
        visitor = str(uuid4())
        events = [{'event': 'page_view', 'visitor_id': visitor, 'event_id': str(uuid4()), 'device': 'pc'} for _ in range(5)]
        responses = await asyncio.gather(*[self.client.post(f'/api/public/videos/{video["id"]}/events', json=e) for e in events * 2])
        self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
        stats = (await self.client.get('/api/work/analytics')).json()
        self.assertEqual(stats['totals']['page_view'], {'count': 5, 'visitors': 1})
        self.assertEqual(stats['daily'][0]['visitors'], 1)

    async def test_page_view_uv_deduplicates_dates_videos_and_creator_filters(self):
        from datetime import timedelta
        from uuid import UUID
        from app.models import WorkVideo
        from app.services import growth_service as growth
        creator, first = await self.resource()
        second = await self.create_video(creator, 'work')
        other_creator, third = await self.resource()
        visitor = str(uuid4())
        now = growth.utcnow()
        async with self.factory() as db:
            videos = [await db.get(WorkVideo, UUID(item['id'])) for item in (first, second, third)]
            for row, when in [(videos[0], now - timedelta(days=1)), (videos[0], now),
                              (videos[0], now), (videos[1], now), (videos[2], now)]:
                with patch.object(growth, 'utcnow', return_value=when):
                    await growth.record_event(db, row, 'page_view', visitor)
            await db.commit()
            stats = await growth.analytics(db, videos[0].user_id, 7)
            self.assertEqual(stats['totals']['page_view'], {'count': 5, 'visitors': 1})
            self.assertEqual([row['visitors'] for row in stats['daily']], [1, 1])
            scoped = await growth.analytics(db, videos[0].user_id, 7, creator_id=UUID(creator['id']))
            self.assertEqual(scoped['totals']['page_view'], {'count': 4, 'visitors': 1})
            scoped = await growth.analytics(db, videos[0].user_id, 7, creator_id=UUID(other_creator['id']))
            self.assertEqual(scoped['totals']['page_view'], {'count': 1, 'visitors': 1})
            scoped = await growth.analytics(db, videos[0].user_id, 7, video_id=videos[0].id)
            self.assertEqual(scoped['totals']['page_view'], {'count': 3, 'visitors': 1})

    async def test_claim_retry_keeps_original_attribution(self):
        creator, video = await self.resource()
        entry = (await self.client.post(f'/api/work/videos/{video["id"]}/resource-link')).json()['url'].split('entry=')[1]
        scheme = (await self.client.post('/api/work/recommendations', json={
            'name': 'Retry', 'enabled': True, 'creator_ids': [creator['id']], 'count': 1,
            'rules': [{'kind': 'latest', 'probability': 100, 'limit': 10, 'days': 7, 'items': []}]})).json()
        visitor = str(uuid4())
        claim = {'uid': creator['uid'], 'bvid': video['bvid'], 'followed': True, 'liked': True,
                 'coined': True, 'favorited': True, 'visitor_id': visitor, 'event_id': str(uuid4()), 'device': 'pc'}
        path = f'/api/public/videos/{video["id"]}'
        self.assertEqual((await self.client.post(path + '/claim', json=claim)).status_code, 200)
        batch = (await self.client.get(f'/api/public/entry/{entry}/recommendations?placement=claim')).json()
        event = {'event': 'recommendation_click', 'visitor_id': visitor, 'event_id': str(uuid4()), 'device': 'pc',
                 'scheme_id': scheme['id'], 'placement': 'claim', 'recommendation_token': batch['recommendation_token']}
        self.assertEqual((await self.client.post(path + '/events', json=event)).status_code, 200)
        retry = await self.client.post(path + '/claim', json=claim)
        self.assertEqual(retry.status_code, 200, retry.text)
        effects = (await self.client.get('/api/work/analytics')).json()['recommendation_effects']
        self.assertEqual(effects[0]['claims'], 0)

    async def test_retention_maintenance_and_missing_secret(self):
        from datetime import timedelta
        from uuid import UUID
        from sqlalchemy import select, update
        from app.models import AnalyticsEvent, AnalyticsMaintenance, WorkVideo
        from app.services import growth_service as growth
        _, video = await self.resource()
        old = growth.utcnow() - timedelta(days=91)
        async with self.factory() as db:
            row = await db.get(WorkVideo, UUID(video['id']))
            with patch.object(growth, 'utcnow', return_value=old):
                await growth.record_event(db, row, 'page_view', str(uuid4()))
            await db.execute(update(AnalyticsMaintenance).values(next_run=old))
            await db.commit()
            await growth.maintain_analytics(db)
            await db.commit()
            self.assertIsNone(await db.scalar(select(AnalyticsEvent).where(AnalyticsEvent.video_id == row.id)))
            with patch.object(growth, 'utcnow', return_value=old):
                stats = await growth.analytics(db, row.user_id, 1)
            self.assertEqual(stats['totals']['page_view'], {'count': 1, 'visitors': 1})
        with patch('app.config.settings.analytics_secret', ''), patch('app.config.settings.skill_signing_secret', ''):
            visitor = str(uuid4())
            response = await self.client.post(f'/api/public/videos/{video["id"]}/events', json={
                'event': 'page_view', 'visitor_id': visitor, 'event_id': str(uuid4()), 'device': 'pc'})
            self.assertEqual(response.status_code, 200, response.text)
            stats = (await self.client.get('/api/work/analytics')).json()
            self.assertFalse(stats['identity_available'])
            self.assertEqual(stats['totals']['page_view'], {'count': 1, 'visitors': 0})
            async with self.factory() as db:
                event = await db.scalar(select(AnalyticsEvent).where(AnalyticsEvent.video_id == UUID(video['id'])))
                self.assertEqual(event.visitor_hash, '')

    async def test_claim_uv_uses_only_anonymous_visitor(self):
        creator, video = await self.resource()
        payload = {'uid': creator['uid'], 'bvid': video['bvid'], 'followed': True, 'liked': True,
                   'coined': True, 'favorited': True, 'visitor_id': str(uuid4())}
        with patch('app.config.settings.analytics_secret', 'test-secret-at-least-32-characters'):
            for identity in ({}, {'toy_open_id': 'private'}):
                response = await self.client.post(f'/api/public/videos/{video["id"]}/claim',
                    json={**payload, **identity, 'event_id': str(uuid4())})
                self.assertEqual(response.status_code, 200, response.text)
            stats = (await self.client.get('/api/work/analytics')).json()
            self.assertEqual(stats['totals']['claim_success'], {'count': 2, 'visitors': 1})
            payload.pop('visitor_id')
            response = await self.client.post(f'/api/public/videos/{video["id"]}/claim', json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            stats = (await self.client.get('/api/work/analytics')).json()
            self.assertEqual(stats['totals']['claim_success'], {'count': 3, 'visitors': 1})

    async def test_selected_candidates_ignore_limit(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from app.services import growth_service as growth
        creator = SimpleNamespace(id=uuid4(), user_id=uuid4())
        videos = [SimpleNamespace(id=uuid4(), creator_id=creator.id, bvid='BV1234567890', title='Video', cover_url='',
                                  description='', published_at=None, views=0, duration=0, categories=[]) for _ in range(3)]
        db = SimpleNamespace(scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: videos)))
        scheme = SimpleNamespace(count=6, allow_cross_creator=False, rules=[{'kind': 'selected', 'probability': 100, 'limit': 1,
            'items': [{'video_id': str(v.id), 'weight': i + 1} for i, v in enumerate(videos)]}])
        with patch.object(growth, 'resource_videos', new=AsyncMock(return_value=videos)):
            result = await growth.recommend(db, creator, scheme, None)
        self.assertEqual({i['video_id'] for i in result}, {str(v.id) for v in videos})

    async def test_fixed_quota_sampling_preserves_overlapping_pools_and_fills_shortages(self):
        from app.services.growth_service import sample_recommendations
        rules = [{'kind': 'latest', 'quota': 2}, {'kind': 'hot', 'quota': 2}, {'kind': 'selected', 'quota': 2}]
        pools = [[{'video_id': i} for i in ids] for ids in [('a', 'b', 'c', 'd'), ('a', 'b'), ('e', 'f')]]
        result = sample_recommendations(rules, pools, 6, random.Random(1))
        self.assertEqual(len({item['video_id'] for item in result}), 6)
        self.assertEqual([sum(item['rule'] == rule['kind'] for item in result) for rule in rules], [2, 2, 2])
        pools[1] = []
        result = sample_recommendations(rules, pools, 6, random.Random(1))
        self.assertEqual(len({item['video_id'] for item in result}), 6)

    async def test_specified_recommendation_can_cross_authors_within_workspace(self):
        creator, video = await self.resource()
        other, other_video = await self.resource()
        entry = (await self.client.post(f'/api/work/videos/{video["id"]}/resource-link')).json()['url'].split('entry=')[1]
        payload = {'name': 'Cross author', 'enabled': True, 'creator_ids': [creator['id']], 'count': 1,
                   'rules': [{'kind': 'selected', 'quota': 1, 'limit': 10, 'days': 7,
                              'items': [{'video_id': other_video['id'], 'weight': 1}]}]}
        response = await self.client.post('/api/work/recommendations', json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        scheme = response.json()
        self.assertFalse(scheme['allow_cross_creator'])
        url = f'/api/public/entry/{entry}/recommendations?placement=claim&exclude_video_id={video["id"]}'
        self.assertEqual((await self.client.get(url)).json()['items'], [])
        updated = await self.client.put(f'/api/work/recommendations/{scheme["id"]}', json={
            **payload, 'version': scheme['version'], 'allow_cross_creator': True})
        self.assertEqual(updated.status_code, 200, updated.text)
        batch = (await self.client.get(url)).json()
        self.assertEqual([item['video_id'] for item in batch['items']], [other_video['id']])
        self.assertFalse(batch['items'][0]['same_creator'])
        self.assertEqual(batch['items'][0]['toy_url'], other['toy_url'] + '&entry=' + batch['items'][0]['entry'])
        target = (await self.client.get('/api/public/entry', params={'entry': batch['items'][0]['entry']})).json()
        self.assertEqual(target['from_bvid'], other_video['bvid'])
        event = {'event': 'recommendation_click', 'visitor_id': str(uuid4()), 'event_id': str(uuid4()),
                 'device': 'pc', 'scheme_id': batch['scheme_id'], 'placement': 'claim',
                 'recommendation_token': batch['recommendation_token']}
        response = await self.client.post(f'/api/public/videos/{other_video["id"]}/events', json=event)
        self.assertEqual(response.status_code, 200, response.text)

    async def test_claim_recovers_explicit_click_and_retry_is_idempotent(self):
        from datetime import datetime, timedelta
        from sqlalchemy import update
        from app.models import RecommendationBatch
        from app.services.growth_service import utcnow
        creator, video = await self.resource()
        path = f'/api/public/videos/{video["id"]}'
        entry = (await self.client.post(f'/api/work/videos/{video["id"]}/resource-link')).json()['url'].split('entry=')[1]
        scheme = (await self.client.post('/api/work/recommendations', json={
            'name': 'Recovery', 'enabled': True, 'creator_ids': [creator['id']], 'count': 1,
            'rules': [{'kind': 'latest', 'probability': 100, 'limit': 10, 'days': 7, 'items': []}]})).json()
        batch = (await self.client.get(f'/api/public/entry/{entry}/recommendations?placement=library')).json()
        self.assertGreater(datetime.fromisoformat(batch['expires_at']), utcnow())
        context = {'recommendation_token': batch['recommendation_token'], 'scheme_id': scheme['id'],
                   'placement': 'library', 'recommendation_click_id': str(uuid4())}
        payload = {'uid': creator['uid'], 'bvid': video['bvid'], 'followed': True, 'liked': True,
                   'coined': True, 'favorited': True, 'visitor_id': str(uuid4()), 'event_id': str(uuid4()), **context}
        for invalid in ({'recommendation_token': 'forged'}, {'placement': 'claim'}, {'scheme_id': str(uuid4())}):
            response = await self.client.post(path + '/claim', json={**payload, **invalid})
            self.assertEqual(response.status_code, 422, response.text)
        exposure_only = {k: v for k, v in payload.items() if k != 'recommendation_click_id'}
        self.assertEqual((await self.client.post(path + '/claim', json=exposure_only)).status_code, 422)
        for _ in range(2):
            response = await self.client.post(path + '/claim', json=payload)
            self.assertEqual(response.status_code, 200, response.text)
        event = {'event': 'recommendation_click', 'visitor_id': payload['visitor_id'], 'device': 'pc',
                 'event_id': context['recommendation_click_id'], **{k: context[k] for k in ('recommendation_token', 'scheme_id', 'placement')}}
        self.assertEqual((await self.client.post(path + '/events', json=event)).status_code, 200)
        stats = (await self.client.get('/api/work/analytics')).json()
        self.assertEqual(stats['recommendation_effects'][0]['clicks'], 1)
        self.assertEqual(stats['recommendation_effects'][0]['claims'], 1)
        async with self.factory() as db:
            await db.execute(update(RecommendationBatch).where(RecommendationBatch.token == batch['recommendation_token'])
                             .values(expires_at=utcnow() - timedelta(seconds=1)))
            await db.commit()
        self.assertEqual((await self.client.post(path + '/claim', json=payload)).status_code, 200)
        fresh_claim = {**payload, 'event_id': str(uuid4()), 'recommendation_click_id': str(uuid4())}
        self.assertEqual((await self.client.post(path + '/claim', json=fresh_claim)).status_code, 422)
        plain = {k: v for k, v in fresh_claim.items() if k not in context}
        plain['visitor_id'] = str(uuid4())
        self.assertEqual((await self.client.post(path + '/claim', json=plain)).status_code, 200)
        self.assertEqual((await self.client.get('/api/work/analytics')).json()['recommendation_effects'][0]['claims'], 1)

    async def test_toy_identity_redacted(self):
        secret = 'never-log-this-identity'
        result = runtime_logs.body_data(('{"toy_open_id":"' + secret + '"}').encode())
        self.assertNotIn(secret, str(result))
