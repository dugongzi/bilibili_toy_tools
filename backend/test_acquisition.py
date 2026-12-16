import unittest
from uuid import uuid4
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Acquisition, utcnow
from app.services import acquisition as service


class LocalDB:
    def __init__(self, session):
        self.session = session

    async def execute(self, stmt, rows):
        self.session.execute(stmt, rows)

    async def commit(self):
        self.session.commit()

    async def scalars(self, stmt):
        return self.session.scalars(stmt)


class AcquisitionTest(unittest.IsolatedAsyncioTestCase):
    def test_sync_settings_validation(self):
        from app.schemas import QwenConfigInput
        config = QwenConfigInput()
        self.assertTrue(config.acquisition_auto_sync)
        self.assertEqual(config.acquisition_sync_minutes, 360)
        for value in (4, 10081, 5.5, True):
            with self.assertRaises(ValueError):
                QwenConfigInput(acquisition_sync_minutes=value)

    async def test_scheduler_honors_enabled_interval_and_config_changes(self):
        user = uuid4()
        db = AsyncMock()
        db.scalars.return_value.all = MagicMock(return_value=[user])
        session = MagicMock()
        session.return_value.__aenter__ = AsyncMock(return_value=db)
        session.return_value.__aexit__ = AsyncMock(return_value=False)
        config = {'acquisition_auto_sync': True, 'acquisition_sync_minutes': 5}
        client = MagicMock()
        client.return_value.query_value = AsyncMock(return_value=[])
        client.return_value.close = AsyncMock()
        service._sync_attempts.clear()
        try:
            with patch.object(service, 'SessionLocal', session), \
                    patch('app.api.routes.read_qwen_config', AsyncMock(side_effect=lambda *args: (config.copy(), 1))), \
                    patch.object(service, 'current_setup', AsyncMock(return_value=({'channel': []}, 'share'))), \
                    patch.object(service, 'WpsQueryClient', client), patch.object(service, 'monotonic', return_value=1000):
                await service.sync_all()
                await service.sync_all()
                self.assertEqual(client.return_value.query_value.await_count, 1)
                with patch.object(service, 'monotonic', return_value=1301):
                    await service.sync_all()
                self.assertEqual(client.return_value.query_value.await_count, 2)
                config['acquisition_auto_sync'] = False
                await service.sync_all()
                self.assertEqual(client.return_value.query_value.await_count, 2)
                config['acquisition_auto_sync'] = True
                await service.sync_all()
                self.assertEqual(client.return_value.query_value.await_count, 3)
        finally:
            service._sync_attempts.clear()

    def test_channels(self):
        config = dict(
            download_url='https://example.org/?response-content-disposition=attachment%3Bfilename%3Dqwenworkcn-xingdoukejiDownload549_setup-x64.exe',
            download_url_macos='?utm_content=macload101',
            h5_url='?utm_content=28newcomer307-xingdoukejiDownload549_setup-x64.exe',
            official_url='?utm_content=banner386')
        self.assertEqual(list(service.channels(config)), ['download549', 'macload101', '28newcomer307', 'banner386'])
        config['h5_url'] = config['official_url']
        self.assertEqual(len(service.channels(config)), 3)

    def test_invalid(self):
        row = dict(F='2026/12/10', G='banner386', H=1)
        for rows in [[], [{'fields': row | {'H': -1}}], [{'fields': row | {'G': 'other'}}],
                     [{'fields': row}, {'fields': row | {'H': 2}}]]:
            with self.assertRaises(ValueError):
                service.normalize(rows, {'banner386'})

    async def test_save(self):
        engine = create_engine('sqlite://')
        self.addCleanup(engine.dispose)
        Acquisition.__table__.create(engine)
        user = uuid4()
        day = (utcnow() + timedelta(hours=8)).strftime('%Y/%m/%d')
        row = dict(fields=dict(F=day, G='banner386', H=1))
        with Session(engine) as session, patch.object(service, 'current_channels', return_value={'banner386': []}):
            db = LocalDB(session)
            await service.save(db, user, [row, row])
            await service.save(db, user, [row])
            self.assertEqual((await service.report(db, user, 7))['total'], 1)
            self.assertEqual(len((await service.report(db, user, 90))['daily']), 1)
            row['fields']['H'] = 3
            await service.save(db, user, [row])
            row['fields']['H'] = 2
            await service.save(db, user, [row], utcnow() - timedelta(days=1))
            self.assertEqual((await service.report(db, user, 7))['total'], 3)
            self.assertEqual((await service.report(db, uuid4(), 7))['total'], 0)
            today = (utcnow() + timedelta(hours=8)).date()
            for offset in (20, 89, 90):
                session.add(Acquisition(user_id=user, day=today - timedelta(days=offset), code='banner386', count=1, updated_at=utcnow()))
            session.commit()
            result = await service.report(db, user, 90)
            self.assertEqual(len(result['daily']), 90)
            self.assertEqual(result['total'], 5)
            self.assertEqual(len((await service.report(db, user, 21))['daily']), 21)

    async def test_sync(self):
        engine = create_engine('sqlite://')
        self.addCleanup(engine.dispose)
        Acquisition.__table__.create(engine)
        user = uuid4()
        day = (utcnow() + timedelta(hours=8)).strftime('%Y/%m/%d')

        class FakeClient:
            def __init__(self, share_id): self.share_id = share_id
            async def __aenter__(self): return self
            async def __aexit__(self, *exc): pass
            async def query_value(self, code): return [dict(fields=dict(F=day, G=code, H=2))]

        with Session(engine) as session, patch.object(service, 'current_channels', return_value={'banner386': []}), \
                patch.object(service, 'current_setup', return_value=({'banner386': []}, 'XGzJNOvU')), \
                patch.object(service, 'WpsQueryClient', FakeClient):
            db = LocalDB(session)
            self.assertEqual(await service.sync(db, user), 1)
            self.assertEqual((await service.report(db, user, 7))['total'], 2)
            with patch.object(service, 'current_setup', return_value=({'banner386': []}, '')):
                with self.assertRaises(ValueError):
                    await service.sync(db, user)

    def test_share_id(self):
        from app.schemas import QwenConfigInput
        self.assertEqual(QwenConfigInput(wps_share_id='XGzJNOvU').wps_share_id, 'XGzJNOvU')
        self.assertEqual(
            QwenConfigInput(wps_share_id='https://web.wps.cn/etapps/query/q/XGzJNOvU?ch=mo_browser').wps_share_id,
            'XGzJNOvU')
        with self.assertRaises(ValueError):
            QwenConfigInput(wps_share_id='bad/id!')
