import asyncio
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
import subprocess
import sys
import unittest
from uuid import UUID, uuid4
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from pydantic import ValidationError
from app.services import bili_service

import httpx
import psycopg
from psycopg import sql
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth import COOKIE, bootstrap_admin, check_password, hash_password, token_hash
from app.config import Settings, settings
from app.db import get_session
from app.main import app
from app.api import routes
from app.models import BenchmarkCreator, BenchmarkVideo, Session, User, WorkCreator, WorkVideo, utcnow
from app.schemas import UserInput, UserUpdate


if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def mock_latest_videos(upstream):
    async def read_latest(uid, creator_id, progress=None, limit=5):
        data = await upstream('/x/space/wbi/arc/search', {'mid': uid})
        return [await bili_service.read_video(item['bvid'], creator_id, uid)
                for item in data['list']['vlist'][:limit]]
    return read_latest


class DatabaseApiTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.database = f'btt_test_{uuid4().hex}'
        cls.host = os.environ.get('TEST_DB_HOST', '127.0.0.1')
        cls.connection_args = dict(host=cls.host, port=settings.db_port, user=settings.postgres_user,
                                   password=settings.postgres_password, dbname=settings.postgres_db)
        with psycopg.connect(**cls.connection_args, autocommit=True) as connection:
            connection.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(cls.database)))
        try:
            environment = {**os.environ, 'DB_HOST': cls.host, 'POSTGRES_DB': cls.database}
            result = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                    cwd=Path(__file__).parent, env=environment, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(f'Alembic migration failed: {result.stdout}\n{result.stderr}')
            for command in (['check'], ['downgrade', 'base'], ['upgrade', 'head']):
                result = subprocess.run([sys.executable, '-m', 'alembic', *command],
                                        cwd=Path(__file__).parent, env=environment, capture_output=True, text=True)
                if result.returncode:
                    raise RuntimeError(f'Alembic {command} failed: {result.stdout}\n{result.stderr}')
            print('PostgreSQL temporary database: Alembic upgrade/check/downgrade/upgrade succeeded')
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        with psycopg.connect(**cls.connection_args, autocommit=True) as connection:
            connection.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(cls.database)))

    async def test_standalone_skills_lifecycle(self):
        from app.models import StandaloneSkill
        trace, span = '1' * 32, '2' * 16
        headers = {'traceparent': f'00-{trace}-{span}-01', 'b3': f'{trace}-{span}'}
        payload = {'name': 'Office helper', 'description': 'Independent', 'instruction': 'private-office-content', 'duration_seconds': None}
        with patch.object(settings, 'skill_public_origin', 'http://test'), patch.object(settings, 'skill_signing_secret', 's' * 32):
            for invalid in (0, -1, 59, True, 1.5):
                response = await self.client.post('/api/work/skills', json={**payload, 'duration_seconds': invalid})
                self.assertEqual(response.status_code, 422, response.text)
            result = await self.client.post('/api/work/skills', json=payload)
            self.assertEqual(result.status_code, 200, result.text)
            skill = result.json()
            self.assertIsNone(skill['expires_at'])
            self.assertEqual(skill['read_count'], 0)
            self.assertIsNone(skill['last_read_at'])
            url, skill_id = skill['url'], skill['id']
            self.assertIn(skill, (await self.client.get('/api/work/skills')).json())
            self.assertEqual((await self.admin_client.get('/api/work/skills')).json(), [])
            self.assertEqual((await self.admin_client.delete('/api/work/skills/' + skill_id)).status_code, 404)
            self.assertEqual((await self.admin_client.post('/api/work/skills/' + skill_id + '/link')).status_code, 404)
            result = await self.client.get(url)
            self.assertEqual(result.status_code, 200)
            self.assertNotIn(payload['instruction'], result.text)
            result = await self.client.get(url, headers={**headers, 'accept': 'text/html', 'sec-fetch-mode': 'navigate'})
            self.assertNotIn(payload['instruction'], result.text)
            self.assertIn('text/html', result.headers['content-type'])
            self.assertEqual((await self.client.get('/api/work/skills')).json()[0]['read_count'], 0)
            self.assertIn(payload['instruction'], (await self.client.get(url, headers=headers)).text)
            self.assertEqual((await self.client.head(url, headers=headers)).content, b'')
            self.assertEqual((await self.client.head(url)).content, b'')
            self.assertEqual((await self.client.get('/api/work/skills')).json()[0]['url'], url)
            stats = (await self.client.get('/api/work/skills')).json()[0]
            self.assertEqual(stats['read_count'], 1)
            self.assertIsNotNone(stats['last_read_at'])
            rotated = (await self.client.post('/api/work/skills/' + skill_id + '/link')).json()
            self.assertNotEqual(rotated['url'], url)
            self.assertEqual(rotated['read_count'], 1)
            self.assertEqual((await self.client.get(url, headers=headers)).status_code, 404)
            self.assertIn(payload['instruction'], (await self.client.get(rotated['url'], headers=headers)).text)
            async with self.factory() as db:
                owner = await db.get(User, self.user.id)
                owner.enabled = False
                await db.commit()
            self.assertEqual((await self.client.get(rotated['url'], headers=headers)).status_code, 404)
            async with self.factory() as db:
                owner = await db.get(User, self.user.id)
                owner.enabled = True
                row = await db.get(StandaloneSkill, UUID(skill_id))
                row.expires_at = 1
                await db.commit()
            self.assertEqual((await self.client.get(rotated['url'], headers=headers)).status_code, 404)
            self.assertTrue((await self.client.get('/api/work/skills')).json()[0]['expired'])
            self.assertEqual((await self.client.get('/api/work/skills')).json()[0]['read_count'], 2)
            self.assertEqual((await self.client.delete('/api/work/skills/' + skill_id)).status_code, 200)
            self.assertEqual((await self.client.get(rotated['url'], headers=headers)).status_code, 404)
            timed = await self.client.post('/api/work/skills', json={**payload, 'duration_seconds': 120})
            self.assertEqual(timed.status_code, 200, timed.text)
            self.assertGreater(timed.json()['expires_at'], int(datetime.now().timestamp()))

    async def test_migration_backfills_existing_data(self):
        cls = type(self)
        database = f'btt_backfill_{uuid4().hex}'
        with psycopg.connect(**cls.connection_args, autocommit=True) as connection:
            connection.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)))
        environment = {**os.environ, 'DB_HOST': cls.host, 'POSTGRES_DB': database,
                       'ADMIN_EMAIL': ' Historical.Admin@Example.COM '}
        try:
            result = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', '0001_core'], cwd=Path(__file__).parent,
                                    env=environment, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(f'Alembic historical baseline failed: {result.stdout}\\n{result.stderr}')
            user_id, admin_id, creator_id, video_id = uuid4(), uuid4(), uuid4(), uuid4()
            now = utcnow()
            with psycopg.connect(**{**cls.connection_args, 'dbname': database}) as connection:
                connection.execute('INSERT INTO users(id,name,email,password_hash,enabled,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                                   (user_id, 'Historical user', 'historical@example.com', 'hash', True, now, now))
                connection.execute('INSERT INTO users(id,name,email,password_hash,enabled,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                                   (admin_id, 'Historical admin', 'historical.admin@example.com', 'hash', True, now, now))
                connection.execute('INSERT INTO work_creators(id,created_at,updated_at,version,user_id,uid,name,followers) VALUES (%s,%s,%s,1,%s,%s,%s,0)',
                                   (creator_id, now, now, user_id, '100', 'Historical creator'))
                connection.execute('INSERT INTO work_videos(id,created_at,updated_at,version,user_id,creator_id,bvid,title,category,views,published_at) VALUES (%s,%s,%s,1,%s,%s,%s,%s,%s,0,%s)',
                                   (video_id, now, now, user_id, creator_id, 'BV1234567890', 'Historical video', 'Other', now))
            result = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], cwd=Path(__file__).parent,
                                    env=environment, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            with psycopg.connect(**{**cls.connection_args, 'dbname': database}) as connection:
                self.assertIs(connection.execute('SELECT is_admin FROM users WHERE id=%s', (admin_id,)).fetchone()[0], True)
                self.assertIs(connection.execute('SELECT is_admin FROM users WHERE id=%s', (user_id,)).fetchone()[0], False)
                self.assertEqual(connection.execute('SELECT email FROM users WHERE id=%s', (user_id,)).fetchone()[0], 'historical@example.com')
                self.assertEqual(connection.execute('SELECT count(*) FROM work_videos WHERE id=%s', (video_id,)).fetchone()[0], 1)
                constraints = connection.execute('SELECT conname FROM pg_constraint WHERE conname IN (%s,%s)',
                                                 ('uq_work_creators_id_user_id', 'fk_work_videos_creator_owner')).fetchall()
                self.assertEqual({row[0] for row in constraints}, {'uq_work_creators_id_user_id', 'fk_work_videos_creator_owner'})
                with self.assertRaises(psycopg.errors.ForeignKeyViolation):
                    connection.execute('INSERT INTO work_videos(id,created_at,updated_at,version,user_id,creator_id,bvid,title,category,views,published_at) VALUES (%s,%s,%s,1,%s,%s,%s,%s,%s,0,%s)',
                                       (uuid4(), now, now, uuid4(), creator_id, 'BV1234567891', 'Invalid ownership', 'Other', now))
                connection.rollback()
                self.assertEqual(connection.execute('SELECT count(*) FROM work_videos WHERE bvid=%s', ('BV1234567890',)).fetchone()[0], 1)
        finally:
            with psycopg.connect(**cls.connection_args, autocommit=True) as connection:
                connection.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(database)))

    async def asyncSetUp(self):
        url = make_url(settings.database_url).set(host=self.host, database=self.database)
        self.engine = create_async_engine(url)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False)

        async def database_session():
            async with self.factory() as session:
                yield session

        app.dependency_overrides[get_session] = database_session
        self.password = ' test-password-with-spaces '
        self.email = f'{uuid4().hex}@example.com'
        self.admin_email = f'{uuid4().hex}@example.com'
        async with self.factory() as session:
            self.user = User(name='First user', email=self.email, password_hash=hash_password(self.password))
            self.admin = User(name='Admin user', email=self.admin_email, password_hash=hash_password(self.password), is_admin=True)
            session.add_all([self.user, self.admin])
            await session.commit()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                       base_url='http://testserver', headers={'X-Requested-With': 'BilibiliToyTools'})
        response = await self.client.post('/api/auth/login', json={'email': self.email, 'password': self.password})
        self.assertEqual(response.status_code, 200, response.text)
        self.admin_client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=True),
                                              base_url='http://testserver', headers={'X-Requested-With': 'BilibiliToyTools'})
        response = await self.admin_client.post('/api/auth/login', json={'email': self.admin_email, 'password': self.password})
        self.assertEqual(response.status_code, 200, response.text)

    async def asyncTearDown(self):
        await self.admin_client.aclose()
        await self.client.aclose()
        app.dependency_overrides.clear()
        await self.engine.dispose()

    async def create_creator(self, space='benchmark', **values):
        payload = {'uid': str(uuid4().int)[:20], 'name': 'Creator', **values}
        response = await self.client.post(f'/api/{space}/creators', json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def create_video(self, creator, space='benchmark'):
        response = await self.client.post(f'/api/{space}/videos', json={
            'creator_id': creator['id'], 'bvid': 'BV' + uuid4().hex[:10], 'title': 'Video',
            'published_at': '2026-12-12T00:00:00Z',
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def switch_user(self):
        email = f'{uuid4().hex}@example.com'
        async with self.factory() as session:
            user = User(name='Second user', email=email, password_hash=hash_password(self.password))
            session.add(user)
            await session.commit()
            identity = str(user.id)
        response = await self.client.post('/api/auth/login', json={'email': email, 'password': self.password})
        self.assertEqual(response.status_code, 200, response.text)
        return identity

    async def test_work_task_collection_is_atomic_and_versioned(self):
        creator = await self.create_creator('work')
        video = await self.create_video(creator, 'work')
        path = f'/api/work/videos/{video["id"]}/tasks'
        payload = {'version': video['version'], 'tasks': [{'kind': 'qwen_office', 'title': 'First'}]}
        response = await self.client.put(path, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        saved = response.json()
        self.assertEqual(len(saved['tasks']), 1)
        response = await self.client.put(path, json=payload)
        self.assertEqual(response.status_code, 409, response.text)
        response = await self.client.get(path)
        self.assertEqual(response.json()['items'][0]['title'], 'First')

    async def test_auto_sync_settings_are_admin_only_and_disabled_by_default(self):
        self.assertEqual((await self.client.get('/api/system/auto-sync')).status_code, 403)
        result = await self.admin_client.get('/api/system/auto-sync')
        self.assertEqual(result.status_code, 200, result.text)
        self.assertFalse(result.json()['config']['enabled'])
        payload = {'enabled': True, 'account_interval_hours': 12, 'video_interval_hours': 24,
                   'spacing_seconds': 60, 'latest_limit': 5, 'existing_limit': 10}
        self.assertEqual((await self.client.put('/api/system/auto-sync', json=payload)).status_code, 403)
        saved = await self.admin_client.put('/api/system/auto-sync', json=payload)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertTrue(saved.json()['enabled'])
        self.assertEqual((await self.admin_client.put('/api/system/auto-sync', json={**payload, 'spacing_seconds': 0})).status_code, 422)
        await self.admin_client.put('/api/system/auto-sync', json={**payload, 'enabled': False})

    async def test_reset_sync_restarts_intervals_and_preserves_active_and_manual_tasks(self):
        from app.models import AutoSyncConfig, AutoSyncCycle, AutoSyncTask, ManualSyncTask
        first = await self.create_creator('work')
        second = await self.create_creator('work')
        benchmark = await self.create_creator('benchmark')
        payload = {'enabled': True, 'account_interval_hours': 12, 'video_interval_hours': 24,
                   'spacing_seconds': 60, 'latest_limit': 5, 'existing_limit': 10}
        self.assertEqual((await self.admin_client.put('/api/system/auto-sync', json=payload)).status_code, 200)
        cycle_id, run_id, running_id, pending_id, manual_id = (uuid4() for _ in range(5))
        async with self.factory() as session:
            config = await session.get(AutoSyncConfig, 1)
            config.lease_id, config.lease_until = run_id, utcnow() + timedelta(hours=2)
            session.add(AutoSyncCycle(id=cycle_id, status='running'))
            session.add(AutoSyncTask(id=running_id, cycle_id=cycle_id, position=0, space='work',
                                     creator_id=UUID(first['id']), creator_uid=first['uid'], creator_name=first['name'],
                                     owner_id=self.user.id, status='running', run_id=run_id, details={}))
            session.add(AutoSyncTask(id=pending_id, cycle_id=cycle_id, position=1, space='work',
                                     creator_id=UUID(second['id']), creator_uid=second['uid'], creator_name=second['name'],
                                     owner_id=self.user.id, status='pending', details={}))
            session.add(ManualSyncTask(id=manual_id, space='work', creator_id=UUID(second['id']),
                                       creator_uid=second['uid'], creator_name=second['name'], owner_id=self.user.id,
                                       requested_by=self.admin.id, requested_by_name=self.admin.name,
                                       scope='profile', status='pending', details={}))
            await session.commit()
        self.assertEqual((await self.client.post('/api/system/auto-sync/reset')).status_code, 403)
        response = await self.admin_client.post('/api/system/auto-sync/reset')
        self.assertEqual(response.status_code, 200, response.text)
        reset_at = datetime.fromisoformat(response.json()['reset_at'].replace('Z', '+00:00'))
        self.assertEqual(datetime.fromisoformat(response.json()['next_due_at'].replace('Z', '+00:00')),
                         reset_at + timedelta(hours=12))
        async with self.factory() as session:
            for model, identity in ((WorkCreator, first['id']), (WorkCreator, second['id']),
                                    (BenchmarkCreator, benchmark['id'])):
                creator = await session.get(model, UUID(identity))
                self.assertEqual(creator.auto_sync_attempt_at, reset_at)
            running = await session.get(AutoSyncTask, running_id)
            pending = await session.get(AutoSyncTask, pending_id)
            manual = await session.get(ManualSyncTask, manual_id)
            cycle = await session.get(AutoSyncCycle, cycle_id)
            config = await session.get(AutoSyncConfig, 1)
            self.assertEqual(running.status, 'running')
            self.assertEqual(pending.status, 'skipped')
            self.assertEqual(manual.status, 'pending')
            self.assertEqual(cycle.status, 'running')
            self.assertEqual(config.lease_id, run_id)
            running.status, cycle.status, manual.status = 'interrupted', 'finished', 'skipped'
            config.enabled, config.lease_id, config.lease_until = False, None, None
            await session.commit()

    async def test_auto_sync_preserves_existing_video_title_and_category(self):
        from app.models import AutoSyncConfig, WorkVideo
        from app.schemas import VideoInput
        from app.services import auto_sync
        creator = await self.create_creator('work')
        original = await self.create_video(creator, 'work')
        run_id = uuid4()
        async with self.factory() as session:
            config = await session.get(AutoSyncConfig, 1)
            if not config:
                config = AutoSyncConfig(id=1, enabled=True, account_interval_hours=12, video_interval_hours=24,
                                        spacing_seconds=60, latest_limit=5, existing_limit=10)
                session.add(config)
            config.enabled, config.lease_id, config.lease_until = True, run_id, utcnow() + timedelta(hours=2)
            await session.commit()
            generation = config.generation
        incoming = VideoInput(creator_id=UUID(creator['id']), bvid=original['bvid'], title='Upstream title',
                              category='New category', views=999, published_at=utcnow())
        job = {'id': run_id, 'space': 'work', 'creator_id': UUID(creator['id']), 'owner_id': self.user.id, 'generation': generation}
        with patch.object(auto_sync, 'SessionLocal', self.factory):
            self.assertTrue(await auto_sync.save_video(job, incoming))
        async with self.factory() as session:
            row = await session.get(WorkVideo, UUID(original['id']))
            self.assertEqual(row.title, original['title'])
            self.assertEqual(row.category, original['category'])
            self.assertEqual(row.views, 999)
            self.assertIsNotNone(row.metadata_synced_at)
            config = await session.get(AutoSyncConfig, 1)
            config.enabled = False
            config.lease_id = None
            await session.commit()

    async def test_auto_sync_profile_failure_is_audited_and_stops_video_fetch(self):
        from app.models import AutoSyncConfig, AutoSyncRun
        from app.services import auto_sync
        creator = await self.create_creator('work')
        run_id = uuid4()
        async with self.factory() as session:
            config = await session.get(AutoSyncConfig, 1)
            if not config:
                config = AutoSyncConfig(id=1, account_interval_hours=12, video_interval_hours=24,
                                        spacing_seconds=60, latest_limit=5, existing_limit=10)
                session.add(config)
            config.enabled, config.lease_id, config.lease_until = True, run_id, utcnow() + timedelta(hours=2)
            session.add(AutoSyncRun(id=run_id, space='work', creator_id=UUID(creator['id']),
                                    creator_uid=creator['uid'], creator_name=creator['name'], status='running', details={}))
            await session.commit()
            generation = config.generation
        job = {'id': run_id, 'space': 'work', 'creator_id': UUID(creator['id']), 'uid': creator['uid'], 'generation': generation,
               'owner_id': self.user.id, 'latest_limit': 5, 'existing_limit': 10, 'video_interval_hours': 24}
        with patch.object(auto_sync, 'SessionLocal', self.factory), \
                patch.object(bili_service, 'read_creator', new=AsyncMock(side_effect=HTTPException(502, '获取资料失败'))), \
                patch.object(bili_service, 'read_latest_video_ids', new=AsyncMock()) as latest:
            await auto_sync.run_job(job)
            latest.assert_not_awaited()
        async with self.factory() as session:
            run = await session.get(AutoSyncRun, run_id)
            self.assertEqual(run.status, 'partial')
            self.assertEqual(run.details['latest'], 'skipped')
            self.assertEqual(run.details['errors'][0]['message'], '获取资料失败')
            config = await session.get(AutoSyncConfig, 1)
            self.assertIsNone(config.lease_id)
            config.enabled = False
            await session.commit()

    async def test_auto_sync_audit_and_cycle_tasks_are_paginated_for_admin(self):
        from app.models import AutoSyncCycle, AutoSyncRun, AutoSyncTask
        creator = await self.create_creator('work')
        cycle_id = uuid4()
        async with self.factory() as session:
            session.add(AutoSyncCycle(id=cycle_id, status='running'))
            for position, status in enumerate(('success', 'running', 'pending')):
                session.add(AutoSyncTask(cycle_id=cycle_id, position=position, space='work',
                                         creator_id=UUID(creator['id']), creator_uid=creator['uid'],
                                         creator_name=creator['name'], owner_id=self.user.id,
                                         owner_name=self.user.name, status=status, details={}))
                session.add(AutoSyncRun(space='work', creator_id=UUID(creator['id']), creator_uid=creator['uid'],
                                        creator_name=creator['name'], status=status, details={}))
            await session.commit()
        self.assertEqual((await self.client.get('/api/system/auto-sync/cycle')).status_code, 403)
        response = await self.admin_client.get('/api/system/auto-sync/cycle?page=2&page_size=1')
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body['cycle']['id'], str(cycle_id))
        self.assertEqual(body['total'], 3)
        self.assertEqual(body['counts'], {'success': 1, 'running': 1, 'pending': 1})
        self.assertEqual(body['items'][0]['position'], 1)
        all_tasks = await self.admin_client.get('/api/system/auto-sync/cycle?all_tasks=true&page_size=1')
        self.assertEqual(all_tasks.status_code, 200, all_tasks.text)
        self.assertEqual([item['position'] for item in all_tasks.json()['items']], [0, 1, 2])
        audit = await self.admin_client.get('/api/system/auto-sync?page=2&page_size=1')
        self.assertEqual(audit.status_code, 200, audit.text)
        self.assertGreaterEqual(audit.json()['total'], 3)
        self.assertEqual(len(audit.json()['runs']), 1)
        self.assertEqual((await self.admin_client.get('/api/system/auto-sync/cycle?page=0')).status_code, 422)
        async with self.factory() as session:
            cycle = await session.get(AutoSyncCycle, cycle_id)
            cycle.status, cycle.finished_at = 'finished', utcnow()
            await session.commit()

    async def test_auto_sync_claim_prevents_two_accounts_running_at_once(self):
        from app.models import AutoSyncConfig, AutoSyncTask
        from app.services import auto_sync
        await self.create_creator('work')
        async with self.factory() as session:
            config = await session.get(AutoSyncConfig, 1)
            if not config:
                config = AutoSyncConfig(id=1, enabled=True, account_interval_hours=12, video_interval_hours=24,
                                        spacing_seconds=60, latest_limit=5, existing_limit=10)
                session.add(config)
            config.enabled, config.lease_id, config.lease_until, config.next_run = True, None, None, None
            config.existing_limit = 20
            await session.commit()
        with patch.object(auto_sync, 'SessionLocal', self.factory):
            jobs = await asyncio.gather(auto_sync.claim(), auto_sync.claim())
            self.assertEqual(sum(job is not None for job in jobs), 1)
            job = next(job for job in jobs if job is not None)
            self.assertEqual(job['existing_limit'], 20)
            with patch.object(bili_service, 'read_creator', new=AsyncMock(side_effect=HTTPException(502, '无法获取'))):
                await auto_sync.run_job(job)
        async with self.factory() as session:
            task = await session.get(AutoSyncTask, job['task_id'])
            self.assertEqual(task.status, 'partial')
            self.assertEqual(task.details['errors'][0]['message'], '无法获取')
            config = await session.get(AutoSyncConfig, 1)
            config.enabled = False
            await session.commit()

    async def test_auto_sync_account_list_includes_accounts_outside_the_current_cycle(self):
        from app.models import AutoSyncCycle, AutoSyncTask
        active = await self.create_creator('work')
        waiting = await self.create_creator('work')
        cycle_id = uuid4()
        async with self.factory() as session:
            session.add(AutoSyncCycle(id=cycle_id, status='running'))
            session.add(AutoSyncTask(cycle_id=cycle_id, position=0, space='work',
                                     creator_id=UUID(active['id']), creator_uid=active['uid'],
                                     creator_name=active['name'], owner_id=self.user.id, owner_name=self.user.name,
                                     status='running', details={'stage': 'latest_video', 'latest_done': 2, 'latest_total': 5}))
            await session.commit()
        self.assertEqual((await self.client.get('/api/system/auto-sync/accounts')).status_code, 403)
        response = await self.admin_client.get('/api/system/auto-sync/accounts')
        self.assertEqual(response.status_code, 200, response.text)
        accounts = {item['id']: item for item in response.json()['items']}
        self.assertEqual(accounts[active['id']]['status'], 'running')
        self.assertEqual(accounts[active['id']]['details']['latest_done'], 2)
        self.assertEqual(accounts[active['id']]['details']['latest_total'], 5)
        self.assertEqual(accounts[waiting['id']]['status'], 'waiting')
        self.assertIsNone(accounts[waiting['id']]['next_due_at'])
        async with self.factory() as session:
            cycle = await session.get(AutoSyncCycle, cycle_id)
            cycle.status, cycle.finished_at = 'finished', utcnow()
            await session.commit()

    async def test_auto_sync_history_range_uses_global_settings(self):
        first = await self.create_creator('work')
        second = await self.create_creator('work')
        payload = {'enabled': False, 'account_interval_hours': 12, 'video_interval_hours': 24,
                   'spacing_seconds': 60, 'latest_limit': 5, 'existing_limit': 20}
        self.assertEqual((await self.client.put('/api/system/auto-sync', json=payload)).status_code, 403)
        saved = await self.admin_client.put('/api/system/auto-sync', json=payload)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()['existing_limit'], 20)
        items = {item['id']: item for item in (await self.admin_client.get('/api/system/auto-sync/accounts')).json()['items']}
        self.assertIn(first['id'], items)
        self.assertIn(second['id'], items)
        self.assertNotIn('history_sync_limit', items[first['id']])
        self.assertEqual((await self.admin_client.put('/api/system/auto-sync', json={**payload, 'existing_limit': 0})).status_code, 200)
        self.assertEqual((await self.admin_client.put('/api/system/auto-sync', json={**payload, 'existing_limit': -1})).status_code, 422)

    async def test_auto_sync_recent_history_reuses_latest_and_imports_missing_videos(self):
        from app.models import AutoSyncConfig, AutoSyncRun
        from app.schemas import CreatorInput, VideoInput
        from app.services import auto_sync
        creator = await self.create_creator('work')
        creator_id, run_id = UUID(creator['id']), uuid4()
        bvids = ['BV' + uuid4().hex[:10] for _ in range(3)]
        async with self.factory() as session:
            config = await session.get(AutoSyncConfig, 1)
            if not config:
                config = AutoSyncConfig(id=1, account_interval_hours=12, video_interval_hours=24,
                                        spacing_seconds=60, latest_limit=1, existing_limit=3)
                session.add(config)
            config.enabled, config.lease_id, config.lease_until = True, run_id, utcnow() + timedelta(hours=2)
            session.add(AutoSyncRun(id=run_id, space='work', creator_id=creator_id, creator_uid=creator['uid'],
                                    creator_name=creator['name'], status='running', details={}))
            await session.commit()
            generation = config.generation
        job = {'id': run_id, 'space': 'work', 'creator_id': creator_id, 'uid': creator['uid'],
               'owner_id': self.user.id, 'generation': generation, 'latest_limit': 1, 'existing_limit': 3}
        async def video_detail(bvid, identity, uid):
            return VideoInput(creator_id=identity, bvid=bvid, title='Remote video', published_at=utcnow())
        profile = CreatorInput(uid=creator['uid'], name='Updated creator')
        with patch.object(auto_sync, 'SessionLocal', self.factory), \
                patch.object(bili_service, 'read_creator', new=AsyncMock(return_value=profile)), \
                patch.object(bili_service, 'read_latest_video_ids', new=AsyncMock(return_value=bvids)) as ids, \
                patch.object(bili_service, 'read_video', new=AsyncMock(side_effect=video_detail)) as read_video:
            details = await auto_sync.run_job(job)
        ids.assert_awaited_once_with(creator['uid'], 3)
        self.assertEqual(read_video.await_count, 3)
        self.assertEqual(details['latest_done'], 1)
        self.assertEqual(details['existing_done'], 3)
        self.assertEqual(details['history_reused'], 1)
        self.assertEqual(details['refreshed'], 2)
        self.assertEqual(details['history'], 'ok')
        async with self.factory() as session:
            videos = (await session.scalars(select(WorkVideo).where(WorkVideo.creator_id == creator_id))).all()
            self.assertEqual({item.bvid for item in videos}, set(bvids))
            config = await session.get(AutoSyncConfig, 1)
            config.enabled = False
            await session.commit()

    async def test_manual_profile_sync_runs_when_schedule_is_disabled(self):
        from app.models import AutoSyncConfig, AutoSyncRun, ManualSyncTask
        from app.schemas import CreatorInput
        from app.services import auto_sync
        creator = await self.create_creator('work')
        async with self.factory() as session:
            config = await session.get(AutoSyncConfig, 1)
            if not config:
                config = AutoSyncConfig(id=1, enabled=False, account_interval_hours=12, video_interval_hours=24,
                                        spacing_seconds=60, latest_limit=5, existing_limit=10)
                session.add(config)
            config.enabled, config.lease_id, config.lease_until = False, None, None
            await session.commit()
        path = f"/api/system/auto-sync/accounts/work/{creator['id']}/run"
        self.assertEqual((await self.client.post(path, json={'scope': 'profile'})).status_code, 403)
        queued = await self.admin_client.post(path, json={'scope': 'profile'})
        self.assertEqual(queued.status_code, 202, queued.text)
        self.assertEqual((await self.admin_client.post(path, json={'scope': 'latest'})).status_code, 409)
        with patch.object(auto_sync, 'SessionLocal', self.factory), \
                patch.object(bili_service, 'read_creator', new=AsyncMock(return_value=CreatorInput(uid=creator['uid'], name='Updated'))), \
                patch.object(bili_service, 'read_latest_video_ids', new=AsyncMock()) as video_ids:
            job = await auto_sync.claim()
            self.assertTrue(job['manual'])
            self.assertEqual(job['scope'], 'profile')
            await auto_sync.run_job(job)
            video_ids.assert_not_awaited()
        async with self.factory() as session:
            task = await session.get(ManualSyncTask, UUID(queued.json()['id']))
            run = await session.get(AutoSyncRun, job['id'])
            self.assertEqual(task.status, 'success')
            self.assertEqual(task.details['profile'], 'ok')
            self.assertEqual(task.details['latest'], 'not_requested')
            self.assertEqual(task.details['history'], 'not_requested')
            self.assertEqual(run.details['source'], 'manual')
            self.assertEqual(run.details['requested_by_name'], self.admin.name)

    async def test_manual_history_requires_a_nonzero_configured_range(self):
        creator = await self.create_creator('work')
        payload = {'enabled': False, 'account_interval_hours': 12, 'video_interval_hours': 24,
                   'spacing_seconds': 60, 'latest_limit': 5, 'existing_limit': 0}
        await self.admin_client.put('/api/system/auto-sync', json=payload)
        path = f"/api/system/auto-sync/accounts/work/{creator['id']}/run"
        response = await self.admin_client.post(path, json={'scope': 'history'})
        self.assertEqual(response.status_code, 409)

    async def test_proxy_pool_admin_and_secret_redaction(self):
        import tempfile
        from pathlib import Path
        from app.services import proxy_pool
        with tempfile.TemporaryDirectory() as directory, patch.object(proxy_pool, 'key_path', return_value=Path(directory) / 'proxy.key'):
            self.assertEqual((await self.client.get('/api/system/proxies')).status_code, 403)
            payload = {'text': 'socks5://user:secret@127.0.0.1:1080\nsocks5://user:secret@127.0.0.1:1080\nsocks5://bad:secret@127.0.0.1:1081\nnot-a-proxy'}
            async def measure(value):
                return ('failed', None, '连接失败') if ':1081' in value else ('ok', 12, '')
            with patch.object(proxy_pool, 'measure', new=AsyncMock(side_effect=measure)) as probe:
                result = await self.admin_client.post('/api/system/proxies/import', json=payload)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual([x['status'] for x in result.json()['results']], ['imported', 'duplicate', 'failed', 'invalid'])
            self.assertEqual(probe.await_count, 5)
            self.assertNotIn('secret', result.text)
            listed = await self.admin_client.get('/api/system/proxies')
            self.assertNotIn('secret', listed.text)
            row = listed.json()['items'][0]
            self.assertEqual(len(listed.json()['items']), 1)
            self.assertEqual(row['status'], 'ok')
            self.assertEqual(row['latency_ms'], 12)
            self.assertIsNotNone(row['checked_at'])
            with patch.object(proxy_pool, 'check_one', new=AsyncMock(return_value={**row, 'status': 'ok', 'latency_ms': 12})):
                self.assertEqual((await self.admin_client.post(f"/api/system/proxies/{row['id']}/check")).json()['latency_ms'], 12)
            disabled = await self.admin_client.patch(f"/api/system/proxies/{row['id']}", json={'enabled': False})
            self.assertFalse(disabled.json()['enabled'])
            configured = await self.admin_client.put('/api/system/proxies/config', json={
                'enabled': True, 'scheduled': True, 'interval_minutes': 10})
            self.assertEqual(configured.status_code, 200, configured.text)
            self.assertEqual((await self.admin_client.delete(f"/api/system/proxies/{row['id']}")).status_code, 204)

    async def test_proxy_import_background_returns_job_and_aggregated_progress(self):
        import tempfile
        from app.services import proxy_pool
        good = 'socks5://127.0.0.1:24101'
        bad = 'socks5://127.0.0.1:24102'
        started = asyncio.Event()
        release = asyncio.Event()

        async def measure(value):
            started.set()
            await release.wait()
            if ':24102' in value or value.startswith(('socks5://', 'socks4://')):
                return ('failed', None, '协议不匹配')
            return ('ok', 18, '')

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(proxy_pool, 'key_path', return_value=Path(directory) / 'proxy.key'), \
                patch.object(proxy_pool, 'SessionLocal', self.factory), \
                patch.object(proxy_pool, 'measure', new=AsyncMock(side_effect=measure)) as probe:
            response = await self.admin_client.post('/api/system/proxies/import?background=true', json={
                'text': f'{good}\n{good}\n{bad}\nnot-a-proxy'})
            self.assertEqual(response.status_code, 202, response.text)
            identity = response.json()['id']
            await asyncio.wait_for(started.wait(), timeout=1)
            running = await self.admin_client.get(f'/api/system/proxies/import/{identity}')
            self.assertEqual(running.json()['status'], 'running')
            self.assertEqual(running.json()['results'], [])
            release.set()
            for _ in range(100):
                status = await self.admin_client.get(f'/api/system/proxies/import/{identity}')
                self.assertEqual(status.status_code, 200, status.text)
                if status.json()['status'] != 'running':
                    break
                await asyncio.sleep(.01)
            job = status.json()
            self.assertEqual(job['status'], 'complete')
            self.assertEqual((job['imported'], job['duplicate'], job['failed'], job['invalid']), (1, 1, 1, 1))
            self.assertEqual(job['done'], job['total'])
            self.assertEqual(probe.await_count, 7)
            imported = (await self.admin_client.get('/api/system/proxies')).json()['items']
            self.assertEqual(imported[0]['display'], 'https://127.0.0.1:24101')
            for item in imported:
                await self.admin_client.delete(f"/api/system/proxies/{item['id']}")

    async def test_subscription_only_imports_new_proxies_after_successful_check(self):
        import tempfile
        from app.services import proxy_pool
        good = 'socks5://127.0.0.1:12001'
        bad = 'socks5://127.0.0.1:12002'
        async def measure(value):
            if value.startswith(('socks5://', 'socks4://')) or ':12002' in value:
                return ('failed', None, '协议不匹配')
            return ('ok', 25, '')
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(proxy_pool, 'key_path', return_value=Path(directory) / 'proxy.key'), \
                patch.object(proxy_pool, 'SessionLocal', self.factory), \
                patch.object(proxy_pool, 'fetch_subscription', new=AsyncMock(return_value={good: good, bad: bad})), \
                patch.object(proxy_pool, 'measure', new=AsyncMock(side_effect=measure)) as probe:
            created = await self.admin_client.post('/api/system/proxies/subscriptions', json={
                'url': 'https://example.com/subscription?token=secret', 'interval_minutes': 60})
            self.assertEqual(created.status_code, 201, created.text)
            identity = created.json()['id']
            response = await self.admin_client.post(f'/api/system/proxies/subscriptions/{identity}/refresh')
            self.assertTrue(response.json()['ok'])
            self.assertIn('1 条未通过测速', response.json()['message'])
            listed = (await self.admin_client.get('/api/system/proxies')).json()['items']
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]['status'], 'ok')
            self.assertEqual(listed[0]['display'], 'https://127.0.0.1:12001')
            self.assertEqual(listed[0]['latency_ms'], 25)
            self.assertEqual(probe.await_count, 7)
            await self.admin_client.post(f'/api/system/proxies/subscriptions/{identity}/refresh')
            self.assertEqual(probe.await_count, 14)
            stream = await self.admin_client.post(f'/api/system/proxies/subscriptions/{identity}/refresh?stream=true')
            self.assertEqual(stream.status_code, 200)
            events = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith('data: ')]
            self.assertEqual(events[0]['stage'], 'fetch')
            self.assertEqual(len([event for event in events if event.get('display')]), 2)
            self.assertEqual(events[-1]['stage'], 'complete')
            self.assertTrue(events[-1]['ok'])
            self.assertEqual(probe.await_count, 21)
            self.assertNotIn('secret', stream.text)
            with patch.object(proxy_pool, 'fetch_subscription', new=AsyncMock(
                    side_effect=proxy_pool.SubscriptionFetchError('订阅服务器返回 HTTP 404'))):
                failed = await self.admin_client.post(f'/api/system/proxies/subscriptions/{identity}/refresh')
            self.assertFalse(failed.json()['ok'])
            self.assertIn('HTTP 404', failed.json()['message'])
            self.assertEqual(len((await self.admin_client.get('/api/system/proxies')).json()['items']), 1)
            subscription = (await self.admin_client.get('/api/system/proxies/subscriptions')).json()['items'][0]
            self.assertIn('HTTP 404', subscription['last_result'])
            self.assertEqual((await self.admin_client.delete(f'/api/system/proxies/subscriptions/{identity}')).status_code, 204)

    async def test_proxy_priority_tracks_actual_usage(self):
        import tempfile
        from app.services import proxy_pool
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(proxy_pool, 'key_path', return_value=Path(directory) / 'proxy.key'), \
                patch.object(proxy_pool, 'SessionLocal', self.factory), \
                patch.object(proxy_pool, 'measure', new=AsyncMock(return_value=('ok', 400, ''))):
            response = await self.admin_client.post('/api/system/proxies/import', json={
                'text': 'socks5://127.0.0.1:21001\nsocks5://127.0.0.1:21002'})
            self.assertEqual(response.status_code, 200, response.text)
            rows = (await self.admin_client.get('/api/system/proxies')).json()['items']
            identities = {row['display']: row['id'] for row in rows}
            fast = identities['socks5://127.0.0.1:21001']
            slow = identities['socks5://127.0.0.1:21002']
            await proxy_pool.record_usage(fast, 100, True)
            await proxy_pool.record_usage(slow, 1000, True)
            rows = (await self.admin_client.get('/api/system/proxies')).json()['items']
            self.assertEqual([row['id'] for row in rows], [fast, slow])
            self.assertEqual(rows[0]['usage_count'], 1)
            await proxy_pool.record_usage(fast, 200, False)
            rows = (await self.admin_client.get('/api/system/proxies')).json()['items']
            self.assertEqual([row['id'] for row in rows], [slow, fast])
            self.assertEqual(rows[1]['consecutive_failures'], 1)
            for identity in (fast, slow):
                await self.admin_client.delete(f'/api/system/proxies/{identity}')

    async def test_manual_creator_refresh_and_partial_video_profile(self):
        creator = await self.create_creator('work', name='Manual', followers=123, signature='Keep')
        path = f"/api/work/creators/{creator['id']}/refresh"
        profile = bili_service.CreatorInput(uid=creator['uid'], name='Fresh', followers=456)
        with patch.object(bili_service, 'read_creator', new=AsyncMock(return_value=profile)):
            response = await self.client.post(path, json={'version': creator['version']})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['followers'], 456)
        stale = await self.client.post(path, json={'version': creator['version']})
        self.assertEqual(stale.status_code, 409)
        creator = response.json()
        bvid = 'BV' + uuid4().hex[:10]
        data = {'bvid': bvid, 'pic': '', 'duration': 10,
                'owner': {'mid': creator['uid'], 'name': 'Video author', 'face': ''},
                'title': 'Video', 'stat': {'view': 1, 'like': 0}, 'pubdate': 1700000000}
        with patch.object(bili_service, 'fetch_data', new=AsyncMock(return_value=data)), \
                patch.object(bili_service, 'read_creator', new=AsyncMock(side_effect=HTTPException(503, 'limited'))):
            response = await self.client.post('/api/work/videos/import-link', json={'input': bvid})
        self.assertEqual(response.status_code, 200, response.text)
        stored = (await self.client.get(f"/api/work/creators/{creator['id']}")).json()
        self.assertEqual(stored['followers'], 456)
        self.assertEqual(stored['name'], 'Fresh')

    async def test_matrix_shared_tasks_and_restore(self):
        creator = await self.create_creator('work')
        other_creator = await self.create_creator('work')
        a = await self.create_video(creator, 'work')
        b = await self.create_video(other_creator, 'work')
        async def configure(video, title):
            response = await self.client.put(f"/api/work/videos/{video['id']}/tasks", json={
                'version': video['version'], 'task_versions': {}, 'tasks': [
                    {'kind': 'cloud_drive', 'title': title, 'links': []}]})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()['video']
        a = await configure(a, 'Shared')
        b = await configure(b, 'Original')
        response = await self.client.post('/api/work/matrix-groups', json={
            'name': 'Episode', 'source_video_id': a['id'],
            'video_versions': {a['id']: a['version'], b['id']: b['version']}})
        self.assertEqual(response.status_code, 200, response.text)
        group = response.json()
        async def read(video):
            return (await self.client.get(f"/api/work/videos/{video['id']}/tasks")).json()['items']
        self.assertEqual((await read(b))[0]['title'], 'Shared')
        a = (await self.client.get(f"/api/work/videos/{a['id']}")).json()
        tasks = await read(a)
        response = await self.client.put(f"/api/work/videos/{a['id']}/tasks", json={
            'version': a['version'], 'task_versions': {t['id']: t['version'] for t in tasks},
            'tasks': [{'kind': 'cloud_drive', 'title': 'Updated', 'links': []}]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((await read(b))[0]['title'], 'Updated')
        b = (await self.client.get(f"/api/work/videos/{b['id']}")).json()
        response = await self.client.post('/api/work/matrix-groups/leave', json={
            'version': 1, 'video_versions': {b['id']: b['version']}})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((await read(b))[0]['title'], 'Original')
        current = (await self.client.get('/api/work/matrix-groups')).json()[0]
        response = await self.client.delete(f"/api/work/matrix-groups/{group['id']}?version={current['version']}")
        self.assertEqual(response.status_code, 204, response.text)
        self.assertEqual((await read(a))[0]['title'], 'Shared')

    async def test_matrix_rejects_duplicate_creators(self):
        first = await self.create_creator('work')
        second = await self.create_creator('work')
        a = await self.create_video(first, 'work')
        duplicate = await self.create_video(first, 'work')
        b = await self.create_video(second, 'work')
        path = '/api/work/matrix-groups'
        payload = {'name': 'Episode', 'source_video_id': a['id'],
                   'video_versions': {a['id']: a['version']}}
        self.assertEqual((await self.client.post(path, json=payload)).status_code, 422)
        payload['video_versions'][duplicate['id']] = duplicate['version']
        self.assertEqual((await self.client.post(path, json=payload)).status_code, 409)
        payload['video_versions'] = {a['id']: a['version'], b['id']: b['version']}
        created = await self.client.post(path, json=payload)
        self.assertEqual(created.status_code, 200, created.text)
        group = created.json()
        joined = await self.client.post(f"{path}/{group['id']}/members", json={
            'version': group['version'], 'video_versions': {duplicate['id']: duplicate['version']}})
        self.assertEqual(joined.status_code, 409)
        b = (await self.client.get(f"/api/work/videos/{b['id']}")).json()
        moved = await self.client.put(f"/api/work/videos/{b['id']}", json={
            'version': b['version'], 'creator_id': first['id'], 'title': b['title'],
            'published_at': b['published_at']})
        self.assertEqual(moved.status_code, 409)

    async def test_work_video_auto_import(self):
        uid = str(uuid4().int)[:20]
        bvid = 'BV' + uuid4().hex[:10]
        async def upstream(path, params):
            if path.endswith('/card'):
                return {'card': {'mid': uid, 'name': 'Imported author', 'fans': 123}}
            return {'bvid': bvid, 'pic': '', 'duration': 10, 'owner': {'mid': uid, 'name': 'Imported author'}, 'title': 'Imported video',
                    'tname': 'Tech', 'stat': {'view': 5, 'like': 2}, 'pubdate': 1797033600}
        before_creators = (await self.client.get('/api/work/creators')).json()['total']
        before_videos = (await self.client.get('/api/work/videos')).json()['total']
        with patch.object(bili_service, 'fetch_data', side_effect=upstream):
            preview = await self.client.post('/api/work/videos/preview', json={'input': bvid})
            self.assertEqual(preview.status_code, 200, preview.text)
            self.assertEqual(preview.json()['video']['bvid'], bvid)
            self.assertEqual(preview.json()['creator']['uid'], uid)
            self.assertNotIn('creator_id', preview.json()['video'])
            self.assertEqual((await self.client.get('/api/work/creators')).json()['total'], before_creators)
            self.assertEqual((await self.client.get('/api/work/videos')).json()['total'], before_videos)
            response = await self.client.post('/api/work/videos/import-link', json={'input': bvid})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['bvid'], bvid)
        creators = (await self.client.get('/api/work/creators')).json()['items']
        self.assertTrue(any(row['uid'] == uid for row in creators))

    async def test_sync_network_transaction_and_lock_order(self):
        for space in ('work', 'benchmark'):
            with self.subTest(space=space):
                creator = await self.create_creator(space)
                bvid = 'BV' + uuid4().hex[:10]
                events = []
                request_db = None
                lookup = routes.lookup
                version_check = routes.version_check

                async def tracked_lookup(db, model, identity, actor, lock=False):
                    nonlocal request_db
                    request_db = db
                    return await lookup(db, model, identity, actor, lock)

                def checked_version(row, version):
                    version_check(row, version)
                    events.append('version_checked')

                def executed_sql(connection, cursor, statement, parameters, context, executemany):
                    sql_text = statement.upper()
                    if 'FOR UPDATE' in sql_text or 'PG_ADVISORY_XACT_LOCK' in sql_text:
                        self.assertEqual(events[:3], ['version_checked', 'videos', 'video_detail'])
                        events.append('lock')
                    if sql_text.startswith(('INSERT ', 'UPDATE ', 'DELETE ')):
                        self.assertIn('lock', events)
                        self.assertEqual(events[events.index('lock') + 1], 'version_checked')
                        events.append('write')

                async def upstream(path, params):
                    self.assertIsNotNone(request_db)
                    self.assertFalse(request_db.in_transaction(), path)
                    self.assertNotIn('lock', events)
                    if path.endswith('/card'):
                        events.append('profile')
                        return {'card': {'mid': creator['uid'], 'name': 'Synced profile', 'fans': 321}}
                    if path.endswith('/search'):
                        events.append('videos')
                        return {'list': {'vlist': [{'bvid': bvid}]}}
                    events.append('video_detail')
                    return {'pic': '', 'duration': 10, 'owner': {'mid': creator['uid'], 'name': 'Synced profile'}, 'bvid': bvid, 'title': 'Synced video',
                            'tname': 'Tech', 'stat': {'view': 456, 'like': 78}, 'pubdate': 1700000000}

                event.listen(self.engine.sync_engine, 'before_cursor_execute', executed_sql)
                try:
                    with patch.object(routes, 'lookup', side_effect=tracked_lookup), \
                            patch.object(routes, 'version_check', side_effect=checked_version), \
                            patch.object(bili_service, 'fetch_data', side_effect=upstream), \
                            patch.object(bili_service, 'read_latest_videos', side_effect=mock_latest_videos(upstream)):
                        response = await self.client.post(f"/api/{space}/creators/{creator['id']}/sync",
                                                          params={'version': creator['version']})
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertIn('write', events)
                    self.assertEqual(response.json()['version'], creator['version'] + 1)
                    self.assertEqual(response.json()['name'], creator['name'])
                finally:
                    event.remove(self.engine.sync_engine, 'before_cursor_execute', executed_sql)
                saved = (await self.client.get(f'/api/{space}/videos', params={'creator_id': creator['id'], 'uid': creator['uid']})).json()
                self.assertEqual([video['bvid'] for video in saved['items']], [bvid])

    async def test_sync_rechecks_authentication_after_upstream_wait(self):
        for space in ('work', 'benchmark'):
            for invalidation in ('disabled', 'revoked', 'expired', 'deleted'):
                with self.subTest(space=space, invalidation=invalidation):
                    async with self.factory.begin() as session:
                        user = await session.get(User, self.user.id)
                        user.enabled = True
                    login = await self.client.post('/api/auth/login', json={'email': self.email, 'password': self.password})
                    self.assertEqual(login.status_code, 200, login.text)
                    creator = await self.create_creator(space)
                    bvid = 'BV' + uuid4().hex[:10]
                    token = self.client.cookies.get(COOKIE)

                    async def upstream(path, params):
                        if path.endswith('/card'):
                            return {'card': {'mid': creator['uid'], 'name': 'Rejected profile', 'fans': 999}}
                        if path.endswith('/search'):
                            async with self.factory.begin() as session:
                                user = await session.get(User, self.user.id)
                                stored = await session.scalar(select(Session).where(Session.token_hash == token_hash(token)))
                                if invalidation == 'disabled':
                                    user.enabled = False
                                elif invalidation == 'revoked':
                                    stored.revoked_at = utcnow()
                                elif invalidation == 'expired':
                                    stored.expires_at = utcnow() - timedelta(seconds=1)
                                else:
                                    await session.delete(stored)
                            return {'list': {'vlist': [{'bvid': bvid}]}}
                        return {'pic': '', 'duration': 10, 'owner': {'mid': creator['uid'], 'name': 'Rejected profile'}, 'bvid': bvid, 'title': 'Rejected video',
                                'tname': 'Tech', 'stat': {'view': 1, 'like': 1}, 'pubdate': 1700000000}

                    with patch.object(bili_service, 'fetch_data', side_effect=upstream), \
                            patch.object(bili_service, 'read_latest_videos', side_effect=mock_latest_videos(upstream)):
                        response = await self.client.post(f"/api/{space}/creators/{creator['id']}/sync",
                                                          params={'version': creator['version']})
                    self.assertEqual(response.status_code, 401, response.text)
                    async with self.factory.begin() as session:
                        model = WorkCreator if space == 'work' else BenchmarkCreator
                        video_model = WorkVideo if space == 'work' else BenchmarkVideo
                        row = await session.get(model, UUID(creator['id']))
                        self.assertEqual(row.name, creator['name'])
                        self.assertEqual(row.followers, creator['followers'])
                        self.assertEqual(row.version, creator['version'])
                        self.assertIsNone(await session.scalar(select(video_model).where(video_model.bvid == bvid)))

    async def test_sync_conflict_does_not_write(self):
        for space in ('work', 'benchmark'):
            with self.subTest(space=space):
                creator = await self.create_creator(space)
                original_version = creator['version']
                bvid = 'BV' + uuid4().hex[:10]

                async def change_version(path, params):
                    if path.endswith('/search'):
                        async with self.factory.begin() as session:
                            model = WorkCreator if space == 'work' else BenchmarkCreator
                            target = await session.get(model, UUID(creator['id']))
                            target.version += 1
                        return {'list': {'vlist': [{'bvid': bvid}]}}
                    return {'pic': '', 'duration': 10, 'owner': {'mid': creator['uid'], 'name': 'Rejected profile'}, 'bvid': bvid, 'title': 'Rejected video',
                            'tname': 'Tech', 'stat': {'view': 1, 'like': 1}, 'pubdate': 1700000000}

                with patch.object(bili_service, 'fetch_data', side_effect=change_version), \
                        patch.object(bili_service, 'read_latest_videos', side_effect=mock_latest_videos(change_version)):
                    response = await self.client.post(f"/api/{space}/creators/{creator['id']}/sync",
                                                      params={'version': original_version})
                self.assertEqual(response.status_code, 409, response.text)
                after = (await self.client.get(f"/api/{space}/creators/{creator['id']}")).json()
                self.assertEqual(after['name'], creator['name'])
                self.assertEqual(after['followers'], creator['followers'])
                self.assertEqual(after['version'], original_version + 1)
                videos = (await self.client.get(f'/api/{space}/videos', params={'creator_id': creator['id'], 'uid': creator['uid']})).json()
                self.assertEqual(videos['total'], 0)

    async def test_bili_import_sync_shared_identity_and_failure_rollback(self):
        uid = str(uuid4().int)[:20]
        bvid = 'BV' + uuid4().hex[:10]

        async def upstream(path, params):
            if path.endswith('/card'):
                return {'card': {'mid': uid, 'name': 'Real profile', 'fans': 123}}
            if path.endswith('/search'):
                return {'list': {'vlist': [{'bvid': bvid}]}}
            return {'pic': '', 'duration': 10, 'owner': {'mid': uid, 'name': 'Real profile'}, 'bvid': bvid, 'title': 'Real video', 'tname': '科技',
                    'stat': {'view': 456, 'like': 78}, 'pubdate': 1700000000}

        with patch.object(bili_service, 'fetch_data', side_effect=upstream), \
                patch.object(bili_service, 'read_latest_videos', side_effect=mock_latest_videos(upstream)):
            response = await self.client.post('/api/benchmark/creators/import', json={'uid': '000' + uid})
            self.assertEqual(response.status_code, 200, response.text)
            creator = response.json()
            self.assertEqual(creator['name'], 'Real profile')
            self.assertEqual(creator['created_by'], str(self.user.id))
            await self.switch_user()
            duplicate = await self.client.post('/api/benchmark/creators/import', json={'uid': uid})
            self.assertEqual(duplicate.json()['id'], creator['id'])
            video = await self.client.post('/api/benchmark/videos/import', json={'creator_id': creator['id'], 'bvid': bvid})
            self.assertEqual(video.status_code, 200, video.text)
            self.assertEqual(video.json()['likes'], 78)
            summary_response = await self.client.get('/api/benchmark/summary')
            self.assertEqual(summary_response.status_code, 200, summary_response.text)
            summary_creator = summary_response.json()['creators'][0]
            self.assertEqual(summary_creator['uid'], uid)
            self.assertEqual(summary_creator['views'], 456)
            self.assertEqual(summary_creator['average_views'], 456)
            self.assertIsNotNone(summary_creator['average_engagement_rate'])
            path = f"/api/benchmark/creators/{creator['id']}/sync"
            for version in (1, 2):
                response = await self.client.post(path, params={'version': version})
                self.assertEqual(response.status_code, 200, response.text)
            videos = await self.client.get('/api/benchmark/videos', params={'creator_id': creator['id']})
            self.assertEqual(videos.json()['total'], 1)
            filtered = await self.client.get('/api/benchmark/videos', params={
                'uid': uid, 'published_from': '2023-11-14T00:00:00+00:00',
                'published_to': '2023-11-15T00:00:00+00:00', 'min_views': 400, 'max_views': 500,
            })
            self.assertEqual(filtered.status_code, 200, filtered.text)
            self.assertEqual(filtered.json()['total'], 1)
            self.assertEqual(filtered.json()['items'][0]['bvid'], bvid)
            invalid_range = await self.client.get('/api/benchmark/videos', params={
                'published_from': '2023-11-15T00:00:00+00:00', 'published_to': '2023-11-14T00:00:00+00:00',
            })
            self.assertEqual(invalid_range.status_code, 422)
            invalid_views = await self.client.get('/api/benchmark/videos', params={'min_views': 500, 'max_views': 400})
            self.assertEqual(invalid_views.status_code, 422)
            self.assertEqual(response.json()['created_by'], creator['created_by'])
        with patch.object(bili_service, 'read_latest_videos', new=AsyncMock(side_effect=HTTPException(504, 'B 站请求超时'))), \
                patch.object(bili_service, 'fetch_data', side_effect=upstream):
            failed = await self.client.post(path, params={'version': 3})
            self.assertEqual(failed.status_code, 504, failed.text)
            self.assertTrue(failed.json()['request_id'])
            unchanged = await self.client.get(f"/api/benchmark/creators/{creator['id']}")
            self.assertEqual(unchanged.json()['version'], 3)
        with patch.object(bili_service, 'read_creator', new=AsyncMock(side_effect=HTTPException(502, 'B 站拒绝请求'))):
            failed = await self.client.post('/api/benchmark/creators/import', json={'uid': str(uuid4().int)[:20]})
            self.assertEqual(failed.status_code, 502)

    async def test_admin_bootstrap_validation(self):
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, admin_email='not-an-email', admin_password='secret')
        configured = Settings(_env_file=None, admin_email=' Admin@Example.COM ', admin_password='secret')
        self.assertEqual(configured.admin_email, 'admin@example.com')
        with patch('app.auth.settings.admin_email', ''), patch('app.auth.settings.admin_password', 'secret'):
            with self.assertRaisesRegex(RuntimeError, 'ADMIN_EMAIL'):
                await bootstrap_admin()
        with patch('app.auth.settings.admin_email', self.admin_email), patch('app.auth.settings.admin_password', ''):
            with self.assertRaisesRegex(RuntimeError, 'ADMIN_PASSWORD'):
                await bootstrap_admin()
        with patch('app.auth.settings.admin_email', self.admin_email), patch('app.auth.settings.admin_password', 'secret'), \
                patch('app.db.SessionLocal', self.factory):
            await bootstrap_admin()
            await bootstrap_admin()
            async with self.factory() as session:
                rows = (await session.scalars(select(User).where(User.email == self.admin_email))).all()
            self.assertEqual(len(rows), 1)
            self.assertTrue(rows[0].is_admin)

    async def test_admin_role_source(self):
        response = await self.client.get('/api/auth/me')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()['is_admin'])
        response = await self.admin_client.get('/api/auth/me')
        self.assertTrue(response.json()['is_admin'])

    async def test_user_admin_authorization(self):
        self.assertEqual((await self.client.get('/api/users')).status_code, 403)
        self.assertEqual((await self.client.post('/api/users', json={
            'name': 'Impersonated', 'email': 'impersonated@example.com', 'password': self.password,
            'is_admin': True,
        })).status_code, 403)
        self.assertEqual((await self.client.put(f'/api/users/{self.user.id}', json={
            'name': 'Changed', 'email': self.email, 'enabled': True,
            'updated_at': self.user.updated_at.isoformat(),
        })).status_code, 403)
        users = await self.admin_client.get('/api/users')
        self.assertEqual(users.status_code, 200, users.text)
        managed_email = f'{uuid4().hex}@example.com'
        response = await self.admin_client.post('/api/users', json={
            'name': 'Managed user', 'email': managed_email, 'password': self.password,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()['is_admin'])
        self.assertTrue(check_password(self.password, response.json().get('password_hash', '')) is False)
        created = await self.admin_client.put(f"/api/users/{response.json()['id']}", json={
            'name': 'Managed user', 'email': managed_email, 'enabled': True,
            'password': self.password, 'updated_at': response.json()['updated_at'],
        })
        self.assertEqual(created.status_code, 200, created.text)
        async with self.factory() as session:
            managed = await session.scalar(select(User).where(User.email == managed_email))
            self.assertTrue(check_password(self.password, managed.password_hash))

    async def test_password_whitespace_is_preserved(self):
        self.assertEqual(UserInput(name=' Name ', email='A@EXAMPLE.COM', password=' pass ').password, ' pass ')
        self.assertEqual(UserUpdate(name='Name', email='a@example.com', enabled=True, password=' pass ',
                                    updated_at=utcnow()).password, ' pass ')
        email = f'{uuid4().hex}@example.com'
        created = await self.admin_client.post('/api/users', json={
            'name': 'Spaced password', 'email': email, 'password': ' spaced ',
        })
        self.assertEqual(created.status_code, 200, created.text)
        async with self.factory() as session:
            row = await session.scalar(select(User).where(User.email == email))
            self.assertTrue(check_password(' spaced ', row.password_hash))
            self.assertFalse(check_password('spaced', row.password_hash))

    async def test_user_admin_field_is_forbidden(self):
        self.assertEqual((await self.client.put(f'/api/users/{self.user.id}', json={
            'name': 'Tampered', 'email': self.email, 'enabled': True, 'is_admin': True,
            'updated_at': self.user.updated_at.isoformat(),
        })).status_code, 403)
        self.assertEqual((await self.admin_client.put(f'/api/users/{self.user.id}', json={
            'name': 'Tampered', 'email': self.email, 'enabled': True, 'is_admin': True,
            'updated_at': self.user.updated_at.isoformat(),
        })).status_code, 422)

    async def test_concurrent_admin_deactivation_preserves_last_admin(self):
        second_admin = await self.admin_client.post('/api/users', json={
            'name': 'Second admin', 'email': f'{uuid4().hex}@example.com', 'password': self.password,
        })
        self.assertEqual(second_admin.status_code, 200, second_admin.text)
        async with self.factory() as session:
            user = await session.get(User, UUID(second_admin.json()['id']))
            user.is_admin = True
            await session.execute(User.__table__.update().where(User.id.not_in([self.admin.id, user.id])).values(is_admin=False))
            await session.commit()
            admin_rows = [await session.get(User, self.admin.id), user]
            payloads = [{
                'name': row.name, 'email': row.email, 'enabled': False,
                'updated_at': row.updated_at.isoformat(),
            } for row in admin_rows]
            identities = [str(row.id) for row in admin_rows]
        ready = asyncio.Event()
        arrivals = 0
        import_lock = routes.import_lock

        async def synchronized_lock(db, key):
            nonlocal arrivals
            arrivals += 1
            if arrivals == 2:
                ready.set()
            await asyncio.wait_for(ready.wait(), timeout=5)
            await import_lock(db, key)

        with patch.object(routes, 'import_lock', side_effect=synchronized_lock):
            responses = await asyncio.gather(*[
                self.admin_client.put(f'/api/users/{identity}', json=payload)
                for identity, payload in zip(identities, payloads)
            ])
        self.assertEqual(sorted(response.status_code for response in responses), [200, 409],
                         [response.text for response in responses])
        async with self.factory() as session:
            remaining = await session.scalar(select(User.id).where(User.is_admin.is_(True), User.enabled.is_(True)))
        self.assertIsNotNone(remaining)

    async def test_last_admin_protection(self):
        async with self.factory() as session:
            admins = (await session.scalars(select(User).where(User.is_admin.is_(True), User.id != self.admin.id))).all()
            for admin in admins:
                admin.is_admin = False
            await session.commit()
        response = await self.admin_client.put(f'/api/users/{self.admin.id}', json={
            'name': self.admin.name, 'email': self.admin.email, 'enabled': False,
            'updated_at': self.admin.updated_at.isoformat(),
        })
        self.assertEqual(response.status_code, 409, response.text)
        second_admin = await self.admin_client.post('/api/users', json={
            'name': 'Second admin', 'email': f'{uuid4().hex}@example.com', 'password': self.password,
        })
        self.assertEqual(second_admin.status_code, 200, second_admin.text)
        async with self.factory() as session:
            current_admin = await session.get(User, self.admin.id)
            payload_updated_at = current_admin.updated_at.isoformat()
        response = await self.admin_client.put(f'/api/users/{self.admin.id}', json={
            'name': 'Renamed admin', 'email': self.admin.email, 'enabled': True,
            'updated_at': payload_updated_at,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()['is_admin'])
        updated_at = response.json()['updated_at']
        response = await self.admin_client.put(f'/api/users/{self.admin.id}', json={
            'name': 'Edited admin', 'email': self.admin.email, 'enabled': True,
            'updated_at': updated_at,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['name'], 'Edited admin')
        self.assertTrue(response.json()['is_admin'])

    async def test_video_creator_conflict(self):
        for space in ('work', 'benchmark'):
            first = await self.create_creator(space)
            second = await self.create_creator(space)
            bvid = 'BV1234567890'
            client = self.client if space == 'work' else self.admin_client
            created = await client.post(f'/api/{space}/videos', json={
                'creator_id': first['id'], 'bvid': bvid, 'title': 'First',
                'published_at': '2026-12-12T00:00:00Z',
            })
            self.assertEqual(created.status_code, 200, created.text)
            conflict = await client.post(f'/api/{space}/videos', json={
                'creator_id': second['id'], 'bvid': bvid, 'title': 'Second',
                'published_at': '2026-12-12T00:00:00Z',
            })
            self.assertEqual(conflict.status_code, 409, conflict.text)

    async def test_work_creator_owner_constraint(self):
        creator = await self.create_creator('work')
        other_id = await self.switch_user()
        other_client = httpx.AsyncClient(transport=self.client._transport, base_url='http://testserver',
                                        headers={'X-Requested-With': 'BilibiliToyTools'})
        try:
            with self.assertRaises(IntegrityError):
                async with self.factory.begin() as session:
                    session.add(WorkVideo(user_id=UUID(other_id), creator_id=UUID(creator['id']),
                                         bvid='BV1234567890', title='Invalid', category='Other',
                                         published_at=utcnow()))
        finally:
            await other_client.aclose()

    async def test_authentication_hash_session_and_revocation(self):
        self.assertNotEqual(self.user.password_hash, self.password)
        self.assertTrue(check_password(self.password, self.user.password_hash))
        self.assertFalse(check_password(self.password.strip(), self.user.password_hash))
        token = self.client.cookies.get(COOKIE)
        async with self.factory() as session:
            stored = await session.scalar(select(Session).where(Session.token_hash == token_hash(token)))
            self.assertIsNotNone(stored)
            self.assertNotEqual(stored.token_hash, token)
        response = await self.client.get('/api/auth/me')
        self.assertEqual(response.json()['id'], str(self.user.id))
        self.assertNotIn('password_hash', response.json())
        self.assertEqual((await self.client.post('/api/auth/logout')).status_code, 204)
        self.client.cookies.set(COOKIE, token)
        self.assertEqual((await self.client.get('/api/auth/me')).status_code, 401)
        invalid = await self.client.post('/api/auth/login', json={'email': self.email, 'password': 'wrong'})
        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(invalid.json()['code'], 'unauthenticated')
        self.assertTrue(invalid.json()['request_id'])

    async def test_expired_session_and_disabled_user_are_rejected(self):
        token = self.client.cookies.get(COOKIE)
        async with self.factory() as session:
            stored = await session.scalar(select(Session).where(Session.token_hash == token_hash(token)))
            stored.expires_at = utcnow() - timedelta(seconds=1)
            await session.commit()
        self.assertEqual((await self.client.get('/api/auth/me')).status_code, 401)
        response = await self.client.post('/api/auth/login', json={'email': self.email, 'password': self.password})
        self.assertEqual(response.status_code, 200)
        async with self.factory() as session:
            user = await session.get(User, self.user.id)
            user.enabled = False
            await session.commit()
        self.assertEqual((await self.client.get('/api/auth/me')).status_code, 401)
        response = await self.client.post('/api/auth/login', json={'email': self.email, 'password': self.password})
        self.assertEqual(response.status_code, 401)

    async def test_shared_creator_preserves_first_adder_and_filters(self):
        creator = await self.create_creator(uid='000' + str(uuid4().int)[:20])
        second_id = await self.switch_user()
        duplicate = await self.create_creator(uid=creator['uid'], name='Duplicate')
        self.assertEqual(duplicate['id'], creator['id'])
        self.assertEqual(duplicate['created_by'], str(self.user.id))
        updated = await self.client.put(f"/api/benchmark/creators/{creator['id']}", json={
            'name': 'Updated', 'version': creator['version'], 'category_ids': [],
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()['created_by_name'], 'First user')
        self.assertEqual(updated.json()['updated_by'], second_id)
        response = await self.client.get('/api/benchmark/creators', params={'created_by': str(self.user.id)})
        self.assertIn(creator['id'], [row['id'] for row in response.json()['items']])

    async def test_category_normalization_and_delete_preserve_video(self):
        name = f'Category-{uuid4().hex}'
        category = await self.client.post('/api/benchmark/categories', json={'name': f' {name.upper()} '})
        self.assertEqual(category.status_code, 200, category.text)
        category = category.json()
        duplicate = await self.client.post('/api/benchmark/categories', json={'name': name.lower()})
        self.assertEqual(duplicate.status_code, 409)
        creator = await self.create_creator(category_ids=[category['id']])
        video = await self.create_video(creator)
        response = await self.client.delete(f"/api/benchmark/categories/{category['id']}", params={'version': 1})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {'affected_count': 1, 'affected_creators': 1})
        row = await self.client.get(f"/api/benchmark/creators/{creator['id']}")
        self.assertEqual(row.json()['category_ids'], [])
        self.assertEqual((await self.client.get(f"/api/benchmark/videos/{video['id']}")).status_code, 200)

    async def test_work_owner_isolation_and_spaces_allow_same_uid(self):
        work = await self.create_creator('work')
        benchmark = await self.create_creator(uid=work['uid'])
        self.assertNotEqual(work['id'], benchmark['id'])
        video = await self.create_video(work, 'work')
        await self.switch_user()
        self.assertEqual((await self.client.get(f"/api/work/creators/{work['id']}")).status_code, 404)
        self.assertEqual((await self.client.get(f"/api/work/videos/{video['id']}")).status_code, 404)
        self.assertEqual((await self.client.get('/api/work/creators')).json()['total'], 0)
        self.assertEqual((await self.client.get(f"/api/benchmark/creators/{benchmark['id']}")).status_code, 200)
        self.assertEqual((await self.client.post('/api/work/videos', json={
            'creator_id': work['id'], 'bvid': 'BV1234567890', 'title': 'Forbidden',
            'published_at': '2026-12-12T00:00:00Z',
        })).status_code, 404)

    async def test_validation_version_and_transaction_rollback(self):
        for payload in ({'uid': '0', 'name': 'Invalid'}, {'uid': 123, 'name': 'Invalid'},
                        {'uid': '123', 'name': ' '}, {'uid': '123', 'name': 'Invalid', 'created_by': str(self.user.id)}):
            self.assertEqual((await self.client.post('/api/benchmark/creators', json=payload)).status_code, 422)
        creator = await self.create_creator()
        response = await self.client.put(f"/api/benchmark/creators/{creator['id']}", json={
            'name': 'Rejected', 'version': 1, 'category_ids': [str(uuid4())],
        })
        self.assertEqual(response.status_code, 422)
        row = (await self.client.get(f"/api/benchmark/creators/{creator['id']}")).json()
        self.assertEqual(row['name'], creator['name'])
        for expected in (200, 409):
            response = await self.client.put(f"/api/benchmark/creators/{creator['id']}", json={'name': 'Updated', 'version': 1})
            self.assertEqual(response.status_code, expected, response.text)
        self.assertEqual((await self.client.get('/api/benchmark/creators?page_size=101')).status_code, 422)

    async def test_concurrent_import_and_updates(self):
        uid = str(uuid4().int)[:20]
        responses = await asyncio.gather(*[
            self.client.post('/api/benchmark/creators', json={'uid': uid, 'name': 'Concurrent'})
            for _ in range(4)
        ])
        self.assertTrue(all(response.status_code == 200 for response in responses),
                        [response.text for response in responses])
        identities = {response.json()['id'] for response in responses}
        self.assertEqual(len(identities), 1)
        identity = identities.pop()
        updates = await asyncio.gather(*[
            self.client.put(f'/api/benchmark/creators/{identity}', json={'name': name, 'version': 1})
            for name in ('Update A', 'Update B')
        ])
        self.assertEqual(sorted(response.status_code for response in updates), [200, 409])

    async def test_task_ownership_and_link_validation(self):
        creator = await self.create_creator('work')
        video = await self.create_video(creator, 'work')
        path = f"/api/work/videos/{video['id']}/tasks"
        payload = {'kind': 'cloud_drive', 'title': 'Drive', 'links': [{'label': 'File', 'url': 'javascript:alert(1)'}]}
        self.assertEqual((await self.client.post(path, json=payload)).status_code, 422)
        payload['links'][0]['url'] = 'https://example.com/file'
        response = await self.client.post(path, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        identity = response.json()['id']
        await self.switch_user()
        self.assertEqual((await self.client.get(path)).status_code, 404)
        self.assertEqual((await self.client.put(f'/api/work/tasks/{identity}', json={**payload, 'version': 1})).status_code, 404)
        self.assertEqual((await self.client.delete(f'/api/work/tasks/{identity}?version=1')).status_code, 404)

    async def test_tasks_links_cascade_and_request_protection(self):
        creator = await self.create_creator('work')
        video = await self.create_video(creator, 'work')
        response = await self.client.post(f"/api/work/videos/{video['id']}/tasks", json={
            'kind': 'cloud_drive', 'title': 'Drive', 'links': [{'label': 'File', 'url': 'https://example.com/file'}],
        })
        self.assertEqual(response.status_code, 200, response.text)
        task = response.json()
        self.assertEqual(len(task['links']), 1)
        self.assertEqual((await self.client.delete(f"/api/work/videos/{video['id']}?version=1")).status_code, 204)
        self.assertEqual((await self.client.delete(f"/api/work/tasks/{task['id']}?version=1")).status_code, 404)
        response = await self.client.post('/api/benchmark/categories', json={'name': 'Rejected'}, headers={'Origin': 'https://untrusted.example'})
        self.assertEqual(response.status_code, 403)
        self.client.headers.pop('X-Requested-With')
        response = await self.client.post('/api/benchmark/categories', json={'name': 'Rejected'})
        self.assertEqual(response.status_code, 403)


class BiliTransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.candidates_patch = patch.object(bili_service.proxy_pool, 'candidates', new=AsyncMock(return_value=[]))
        self.route_patch = patch.object(bili_service.proxy_pool, 'record_route', new=AsyncMock())
        self.usage_patch = patch.object(bili_service.proxy_pool, 'record_usage', new=AsyncMock())
        self.candidates_patch.start()
        self.route_patch.start()
        self.usage_patch.start()
        self.addCleanup(self.candidates_patch.stop)
        self.addCleanup(self.route_patch.stop)
        self.addCleanup(self.usage_patch.stop)

    async def test_fast_proxy_returns_without_waiting_for_slow_proxy(self):
        slow = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        fast = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def upstream(client, path, params):
            if client is slow:
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled.set()
            await started.wait()
            return {'value': 'fast'}

        with patch.object(bili_service.proxy_pool, 'candidates', new=AsyncMock(return_value=
                bili_service.proxy_pool.ProxyCandidates([('slow', 'socks5://slow:1'), ('fast', 'socks5://fast:2')], enabled=True))), \
                patch.object(bili_service.httpx, 'AsyncClient', side_effect=[slow, fast]), \
                patch.object(bili_service, '_request_data', new=AsyncMock(side_effect=upstream)):
            result = await asyncio.wait_for(bili_service.fetch_data('/x/web-interface/view', {'bvid': 'fast'}), timeout=1)
        self.assertEqual(result, {'value': 'fast'})
        self.assertTrue(cancelled.is_set())
        self.assertNotIn('slow', bili_service._proxy_cooldowns)
        bili_service.proxy_pool.record_usage.assert_awaited_once()
        self.assertEqual(bili_service.proxy_pool.record_usage.await_args.args[0], 'fast')

    async def test_different_data_requests_are_not_serialized_by_cache_lock(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        both_started = asyncio.Event()
        started = 0
        async def upstream(client, path, params):
            nonlocal started
            started += 1
            if started == 2:
                both_started.set()
            await both_started.wait()
            return {'value': params['bvid']}
        with patch.object(bili_service.httpx, 'AsyncClient', return_value=client), \
                patch.object(bili_service, '_request_data', new=AsyncMock(side_effect=upstream)):
            results = await asyncio.wait_for(asyncio.gather(
                bili_service.fetch_data('/x/web-interface/view', {'bvid': 'first'}),
                bili_service.fetch_data('/x/web-interface/view', {'bvid': 'second'})), timeout=1)
        self.assertEqual([item['value'] for item in results], ['first', 'second'])

    async def test_timed_out_proxy_is_penalized_and_direct_fallback_is_used(self):
        slow = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        direct = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        async def upstream(client, path, params):
            if client is slow:
                await asyncio.Event().wait()
            return {'value': 'direct'}
        with patch.object(bili_service.proxy_pool, 'candidates', new=AsyncMock(return_value=
                bili_service.proxy_pool.ProxyCandidates([('slow', 'socks5://slow:1')], enabled=True))), \
                patch.object(bili_service, '_PROXY_ATTEMPT_SECONDS', .01), \
                patch.object(bili_service.httpx, 'AsyncClient', side_effect=[slow, direct]), \
                patch.object(bili_service, '_request_data', new=AsyncMock(side_effect=upstream)):
            self.assertEqual(await bili_service.fetch_data('/x/web-interface/view', {'bvid': 'timeout'}), {'value': 'direct'})
        self.assertIn('slow', bili_service._proxy_cooldowns)
        self.assertFalse(bili_service.proxy_pool.record_usage.await_args.args[2])

    async def test_socks_protocol_failure_is_retried_on_the_same_proxy(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        with patch.object(bili_service.proxy_pool, 'candidates', new=AsyncMock(return_value=
                bili_service.proxy_pool.ProxyCandidates([('proxy', 'socks5://proxy:1080')], enabled=True))), \
                patch.object(bili_service.httpx, 'AsyncClient', return_value=client), \
                patch.object(bili_service, '_request_data', new=AsyncMock(side_effect=[bili_service.SOCKSError('Malformed reply'), {'value': 9}])) as upstream, \
                patch.object(bili_service.asyncio, 'sleep', new=AsyncMock()):
            self.assertEqual(await bili_service.fetch_data('/x/web-interface/view', {'bvid': 'retry'}), {'value': 9})
        self.assertEqual(upstream.await_count, 2)
        self.assertEqual([call.args[2] for call in bili_service.proxy_pool.record_usage.await_args_list], [False, True])

    async def test_direct_request_retries_transient_failure(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        with patch.object(bili_service.httpx, 'AsyncClient', return_value=client), \
                patch.object(bili_service, '_request_data', new=AsyncMock(side_effect=[HTTPException(504, 'timeout'), {'value': 3}])) as upstream, \
                patch.object(bili_service.asyncio, 'sleep', new=AsyncMock()):
            result = await bili_service.fetch_data('/x/web-interface/view', {'bvid': 'direct-retry'})
        self.assertEqual(result, {'value': 3})
        self.assertEqual(upstream.await_count, 2)

    async def test_all_failed_proxies_use_direct(self):
        failed = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        direct = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        self.candidates_patch.stop()

        async def upstream(client, path, params):
            if client is failed:
                raise HTTPException(504, 'timeout')
            return {'value': 7}

        with patch.object(bili_service.proxy_pool, 'candidates', new=AsyncMock(return_value=
                bili_service.proxy_pool.ProxyCandidates([('failed', 'socks5://127.0.0.1:1080')], enabled=True))), \
                patch.object(bili_service.httpx, 'AsyncClient', side_effect=[failed, direct]) as factory, \
                patch.object(bili_service, '_request_data', new=AsyncMock(side_effect=upstream)):
            self.assertEqual(await bili_service.fetch_data('/x/web-interface/view', {'bvid': 'b'}), {'value': 7})
            self.assertFalse(factory.call_args_list[-1].kwargs['trust_env'])
            bili_service.proxy_pool.record_route.assert_awaited_with('direct')
        self.candidates_patch.start()

    async def test_proxy_rotation_and_direct_fallback(self):
        first = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        second = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        direct = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        self.candidates_patch.stop()
        async def upstream(client, path, params):
            if client is first:
                raise HTTPException(503, 'limited')
            if client is second:
                return {'value': 2}
            return {'value': 3}
        with patch.object(bili_service.proxy_pool, 'candidates', new=AsyncMock(return_value=[
            ('one', 'socks5://127.0.0.1:1080'), ('two', 'socks5://127.0.0.1:1081')])), \
                patch.object(bili_service.httpx, 'AsyncClient', side_effect=[first, second, direct]), \
                patch.object(bili_service, '_request_data', new=AsyncMock(side_effect=upstream)):
            self.assertEqual(await bili_service.fetch_data('/x/web-interface/view', {'bvid': 'a'}), {'value': 2})
            self.assertIn('one', bili_service._proxy_cooldowns)
        self.candidates_patch.start()

    async def asyncTearDown(self):
        await bili_service.close_bili_client()

    async def test_owner_fallback_has_only_available_profile_fields(self):
        owner = bili_service.creator_from_owner({'mid': '123', 'name': 'Author', 'face': ''})
        self.assertNotIn('followers', owner.model_dump(exclude_unset=True))
        self.assertEqual(owner.uid, '123')

    async def test_visitor_cache_and_cooldown(self):
        calls = []

        def handle(request):
            calls.append(request.url.path)
            if request.url.path.endswith('/spi'):
                return httpx.Response(200, json={'code': 0, 'data': {'b_3': 'visitor'}})
            self.assertIn('buvid3=visitor', request.headers['cookie'])
            if len(calls) == 3:
                return httpx.Response(412, text='blocked')
            return httpx.Response(200, json={'code': 0, 'data': {'value': 1}})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        path = '/x/web-interface/view'
        with patch.object(bili_service.httpx, 'AsyncClient', return_value=client):
            first = await bili_service.fetch_data(path, {'bvid': 'a'})
            first['value'] = 2
            self.assertEqual(await bili_service.fetch_data(path, {'bvid': 'a'}), {'value': 1})
            for bvid in ('b', 'c'):
                with self.assertRaises(HTTPException) as caught:
                    await bili_service.fetch_data(path, {'bvid': bvid})
                self.assertEqual(caught.exception.status_code, 503)
            self.assertEqual(len(calls), 3)

    async def test_http_success_timeout_rejection_and_invalid_payload(self):
        client_factory = httpx.AsyncClient
        cases = [
            ({'code': 0, 'data': {'value': 1}}, None),
            ({'code': -412, 'message': 'blocked'}, 503),
            ([], 502),
        ]
        for payload, status in cases:
            await bili_service.close_bili_client()
            transport = httpx.MockTransport(lambda request: httpx.Response(200, json=(
                {'code': 0, 'data': {'b_3': 'visitor'}} if request.url.path.endswith('/spi') else payload)))
            with patch.object(bili_service.httpx, 'AsyncClient', return_value=client_factory(transport=transport)):
                if status:
                    with self.assertRaises(HTTPException) as caught:
                        await bili_service.fetch_data('/x/web-interface/card', {'mid': '1'})
                    self.assertEqual(caught.exception.status_code, status)
                else:
                    self.assertEqual(await bili_service.fetch_data('/x/web-interface/card', {'mid': '1'}), {'value': 1})

        await bili_service.close_bili_client()

        def timeout(request):
            raise httpx.ReadTimeout('timeout', request=request)

        with patch.object(bili_service.httpx, 'AsyncClient', return_value=client_factory(transport=httpx.MockTransport(timeout))):
            with self.assertRaises(HTTPException) as caught:
                await bili_service.fetch_data('/x/web-interface/card', {'mid': '1'})
            self.assertEqual(caught.exception.status_code, 504)

    async def test_verify_requires_authorized_bili_identity(self):
        with self.assertRaises(HTTPException) as caught:
            await bili_service.verify_triple('BV1234567890')
        self.assertEqual(caught.exception.status_code, 501)


if __name__ == '__main__':
    unittest.main(verbosity=2)
