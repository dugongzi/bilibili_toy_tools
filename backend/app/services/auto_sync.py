import asyncio
import logging
import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import (AutoSyncConfig, AutoSyncCycle, AutoSyncRun, AutoSyncTask, ManualSyncTask, BenchmarkCreator, BenchmarkVideo,
                        User, WorkCreator, WorkVideo, utcnow)
from app.services import bili_service
import httpx

logger = logging.getLogger('app.runtime')
_worker = None


async def lock(db):
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended('auto-sync', 0))))


def public_config(row):
    return {'enabled': row.enabled if row else False,
            'account_interval_hours': row.account_interval_hours if row else 12,
            'video_interval_hours': row.video_interval_hours if row else 24,
            'spacing_seconds': row.spacing_seconds if row else 60,
            'latest_limit': row.latest_limit if row else 5,
            'existing_limit': row.existing_limit if row else 10,
            'next_run': row.next_run if row else None,
            'running': bool(row and row.lease_id and row.lease_until and row.lease_until > utcnow())}


async def claim():
    async with SessionLocal() as db:
        await lock(db)
        config = await db.get(AutoSyncConfig, 1)
        now = utcnow()
        if not config:
            return None
        if config.lease_id and config.lease_until and config.lease_until > now:
            return None
        if config.lease_id:
            old = await db.get(AutoSyncRun, config.lease_id)
            if old and old.status == 'running':
                old.status, old.finished_at = 'interrupted', now
                old.details = {**old.details, 'errors': [*old.details.get('errors', []),
                               {'step': 'scheduler', 'message': '任务租约过期，已中断'}]}
            task = await db.scalar(select(AutoSyncTask).where(AutoSyncTask.run_id == config.lease_id))
            if task and task.status == 'running':
                task.status, task.finished_at = 'interrupted', now
                task.details = {**task.details, 'errors': [*task.details.get('errors', []),
                                {'step': 'scheduler', 'message': '任务租约过期，已中断'}]}
            manual = await db.scalar(select(ManualSyncTask).where(ManualSyncTask.run_id == config.lease_id))
            if manual and manual.status == 'running':
                manual.status, manual.finished_at = 'interrupted', now
                manual.details = {**manual.details, 'errors': [*manual.details.get('errors', []),
                                  {'step': 'scheduler', 'message': '任务租约过期，已中断'}]}
            config.lease_id = config.lease_until = None
        manual = await db.scalar(select(ManualSyncTask).where(ManualSyncTask.status == 'pending')
                                 .order_by(ManualSyncTask.created_at, ManualSyncTask.id).limit(1))
        while manual:
            model = WorkCreator if manual.space == 'work' else BenchmarkCreator
            creator = await db.get(model, manual.creator_id)
            owner = await db.get(User, manual.owner_id) if manual.owner_id else None
            if creator and creator.uid == manual.creator_uid and (manual.space != 'work' or (owner and owner.enabled)):
                run_id = uuid.uuid4()
                config.lease_id, config.lease_until = run_id, now + timedelta(hours=2)
                manual.status, manual.run_id = 'running', run_id
                db.add(AutoSyncRun(id=run_id, space=manual.space, creator_id=creator.id, creator_uid=creator.uid,
                                   creator_name=creator.name, owner_id=manual.owner_id, owner_name=manual.owner_name,
                                   status='running', details={'source': 'manual', 'scope': manual.scope,
                                   'requested_by': str(manual.requested_by), 'requested_by_name': manual.requested_by_name}))
                result = {'id': run_id, 'manual_task_id': manual.id, 'manual': True, 'scope': manual.scope,
                          'requested_by': str(manual.requested_by), 'requested_by_name': manual.requested_by_name,
                          'space': manual.space, 'creator_id': creator.id, 'uid': creator.uid,
                          'owner_id': manual.owner_id, 'generation': config.generation,
                          'latest_limit': config.latest_limit, 'existing_limit': config.existing_limit}
                await db.commit()
                return result
            manual.status, manual.finished_at = 'skipped', now
            manual.details = {'errors': [{'step': 'scheduler', 'message': '账号已删除或所属用户已停用'}]}
            await db.flush()
            manual = await db.scalar(select(ManualSyncTask).where(ManualSyncTask.status == 'pending')
                                     .order_by(ManualSyncTask.created_at, ManualSyncTask.id).limit(1))
        if not config.enabled or (config.next_run and config.next_run > now):
            await db.commit()
            return None
        cycle = await db.scalar(select(AutoSyncCycle).where(AutoSyncCycle.status == 'running').order_by(AutoSyncCycle.created_at.desc()).limit(1))
        if cycle:
            await db.flush()
            if not await db.scalar(select(AutoSyncTask.id).where(AutoSyncTask.cycle_id == cycle.id,
                                                                  AutoSyncTask.status.in_(('pending', 'running'))).limit(1)):
                cycle.status, cycle.finished_at = 'finished', now
                cycle = None
        if not cycle:
            cutoff = now - timedelta(hours=config.account_interval_hours)
            eligible = []
            for space, model in (('work', WorkCreator), ('benchmark', BenchmarkCreator)):
                statement = select(model).where((model.auto_sync_attempt_at.is_(None)) | (model.auto_sync_attempt_at <= cutoff))
                if space == 'work':
                    statement = statement.join(User, User.id == WorkCreator.user_id).where(User.enabled.is_(True))
                eligible.extend((space, row) for row in (await db.scalars(statement)).all())
            if not eligible:
                config.next_run = now + timedelta(seconds=config.spacing_seconds)
                await db.commit()
                return None
            eligible.sort(key=lambda pair: (pair[1].auto_sync_attempt_at is not None,
                                            pair[1].auto_sync_attempt_at or now, str(pair[1].id)))
            cycle = AutoSyncCycle(status='running')
            db.add(cycle)
            await db.flush()
            owners = {user.id: user.name for user in (await db.scalars(select(User).where(
                User.id.in_({row.user_id for space, row in eligible if space == 'work'})))).all()}
            for position, (space, creator) in enumerate(eligible):
                owner_id = creator.user_id if space == 'work' else None
                db.add(AutoSyncTask(cycle_id=cycle.id, position=position, space=space, creator_id=creator.id,
                                    creator_uid=creator.uid, creator_name=creator.name, owner_id=owner_id,
                                    owner_name=owners.get(owner_id), status='pending', details={}))
            await db.flush()
        task = None
        creator = None
        while True:
            task = await db.scalar(select(AutoSyncTask).where(AutoSyncTask.cycle_id == cycle.id,
                                   AutoSyncTask.status == 'pending').order_by(AutoSyncTask.position).limit(1))
            if not task:
                cycle.status, cycle.finished_at = 'finished', now
                config.next_run = now + timedelta(seconds=config.spacing_seconds)
                await db.commit()
                return None
            model = WorkCreator if task.space == 'work' else BenchmarkCreator
            creator = await db.get(model, task.creator_id)
            owner = await db.get(User, task.owner_id) if task.owner_id else None
            if creator and creator.uid == task.creator_uid and (task.space != 'work' or (owner and owner.enabled)):
                break
            task.status, task.finished_at = 'skipped', now
            task.details = {'errors': [{'step': 'scheduler', 'message': '账号已删除或所属用户已停用'}]}
            await db.flush()
        space = task.space
        run_id = uuid.uuid4()
        creator.auto_sync_attempt_at = now
        config.lease_id, config.lease_until = run_id, now + timedelta(hours=2)
        run = AutoSyncRun(id=run_id, space=space, creator_id=creator.id, creator_uid=creator.uid,
                          creator_name=creator.name, owner_id=task.owner_id,
                          owner_name=task.owner_name, status='running', details={})
        db.add(run)
        task.status, task.run_id = 'running', run_id
        result = {'id': run_id, 'task_id': task.id, 'space': space, 'creator_id': creator.id, 'uid': creator.uid,
                  'owner_id': creator.user_id if space == 'work' else None,
                  'generation': config.generation,
                  'latest_limit': config.latest_limit, 'existing_limit': config.existing_limit,
                  'video_interval_hours': config.video_interval_hours}
        await db.commit()
        return result


async def valid(db, job):
    config = await db.get(AutoSyncConfig, 1)
    return bool(config and (job.get('manual') or (config.enabled and config.generation == job['generation']))
                and config.lease_id == job['id']
                and config.lease_until and config.lease_until > utcnow())


async def save_profile(job, profile):
    model = WorkCreator if job['space'] == 'work' else BenchmarkCreator
    async with SessionLocal() as db:
        await lock(db)
        if not await valid(db, job):
            return False
        row = await db.scalar(select(model).where(model.id == job['creator_id']).with_for_update())
        if not row or row.uid != job['uid']:
            return False
        for key, value in profile.model_dump(exclude={'uid', 'category_ids'}).items():
            setattr(row, key, value)
        row.profile_synced_at = utcnow()
        row.version += 1
        await db.commit()
        return True


async def save_video(job, video):
    model = WorkVideo if job['space'] == 'work' else BenchmarkVideo
    creator_model = WorkCreator if job['space'] == 'work' else BenchmarkCreator
    async with SessionLocal() as db:
        await lock(db)
        if not await valid(db, job) or not await db.get(creator_model, job['creator_id']):
            return False
        await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(
            f"{job['space']}:video:{job['owner_id'] if job['space'] == 'work' else 'shared'}:{video.bvid}", 0))))
        statement = select(model).where(model.bvid == video.bvid)
        if job['space'] == 'work':
            statement = statement.where(model.user_id == job['owner_id'])
        row = await db.scalar(statement.with_for_update())
        values = video.model_dump(exclude={'category_ids'})
        if row:
            if row.creator_id != job['creator_id']:
                raise ValueError('视频已关联其他作者')
            for key, value in values.items():
                if key not in ('creator_id', 'bvid', 'title', 'category'):
                    setattr(row, key, value)
            row.version += 1
        else:
            if job['space'] == 'work':
                values['user_id'] = job['owner_id']
            row = model(**values)
            db.add(row)
        row.metadata_synced_at = utcnow()
        await db.commit()
        return True


async def checkpoint(job, details):
    task_id = job.get('manual_task_id') or job.get('task_id')
    if not task_id:
        return
    async with SessionLocal() as db:
        await lock(db)
        task = await db.get(ManualSyncTask if job.get('manual') else AutoSyncTask, task_id)
        if task and task.status == 'running' and task.run_id == job['id']:
            task.details = dict(details)
            run = await db.get(AutoSyncRun, job['id'])
            if run and run.status == 'running':
                run.details = dict(details)
            if await valid(db, job):
                config = await db.get(AutoSyncConfig, 1)
                config.lease_until = utcnow() + timedelta(hours=2)
            await db.commit()


class SyncStopped(Exception):
    pass


RETRY_DELAYS = (10, 20, 40)


async def retry_read(action, ensure_running, details, publish, step, bvid=None):
    """Retry transient upstream failures while preserving task cancellation and audit history."""
    for attempt in range(len(RETRY_DELAYS) + 1):
        await ensure_running()
        try:
            result = await action()
            details['retry'] = None
            return result
        except Exception as exc:
            transient = (isinstance(exc, HTTPException) and exc.status_code in (408, 429, 500, 502, 503, 504)) or isinstance(exc, (httpx.TransportError, TimeoutError))
            if not transient or attempt == len(RETRY_DELAYS):
                details['retry'] = None
                raise
            delay = RETRY_DELAYS[attempt]
            retry = {'step': step, 'bvid': bvid, 'attempt': attempt + 1,
                     'max_attempts': len(RETRY_DELAYS), 'delay_seconds': delay,
                     'next_at': (utcnow() + timedelta(seconds=delay)).isoformat()}
            details['retry'] = retry
            details.setdefault('retries', []).append(dict(retry))
            await publish()
            # Check settings frequently so disabling a task also stops queued retries.
            for _ in range(delay):
                await asyncio.sleep(1)
                await ensure_running()
    raise RuntimeError('重试次数异常')


async def run_job(job):
    scope = job.get('scope', 'all')
    details = {'profile': 'pending' if scope in ('all', 'profile') else 'not_requested',
               'latest': 'pending' if scope in ('all', 'latest') else 'not_requested',
               'history': 'pending' if scope in ('all', 'history') else 'not_requested',
               'refreshed': 0, 'imported_or_updated': 0, 'history_reused': 0,
               'errors': [], 'stage': 'profile', 'current_bvid': None, 'done': 0, 'total': 1,
               'latest_done': 0, 'latest_total': None, 'existing_done': 0, 'existing_total': None,
               'history_limit': job['existing_limit'], 'scope': scope,
               'source': 'manual' if job.get('manual') else 'scheduled'}
    if job.get('manual'):
        details.update(requested_by=job['requested_by'], requested_by_name=job['requested_by_name'])
    interrupted = False

    async def ensure_running():
        async with SessionLocal() as db:
            if not await valid(db, job):
                raise SyncStopped('任务已停止或设置已变更')

    async def read_and_save(bvid):
        await ensure_running()
        await asyncio.sleep(1)
        await ensure_running()
        video = await retry_read(lambda: bili_service.read_video(bvid, job['creator_id'], job['uid']),
                                 ensure_running, details, lambda: checkpoint(job, details), details['stage'], bvid)
        if not await save_video(job, video):
            raise SyncStopped('任务已停止或作者已删除')

    try:
        if scope in ('all', 'profile'):
            details['profile'] = 'running'
        else:
            details.update(stage='latest_list', done=0, total=None)
            details['latest' if scope == 'latest' else 'history'] = 'running'
        await checkpoint(job, details)
        if scope in ('all', 'profile'):
            try:
                profile = await retry_read(lambda: bili_service.read_creator(job['uid']), ensure_running,
                                           details, lambda: checkpoint(job, details), 'profile')
                if not await save_profile(job, profile):
                    raise SyncStopped('任务已停止或作者已删除')
                details['profile'] = 'ok'
                if scope == 'all':
                    details.update(latest='running', stage='latest_list', done=0, total=None)
                await checkpoint(job, details)
            except SyncStopped:
                raise
            except Exception as exc:
                details['profile'] = 'failed'
                if scope == 'all':
                    details['latest'], details['history'] = 'skipped', 'skipped'
                details['errors'].append({'step': 'profile', 'message': str(exc.detail) if isinstance(exc, HTTPException) else str(exc)})
                return details
        if scope == 'profile':
            return details
        if scope == 'history' and not job['existing_limit']:
            details.update(history='skipped', stage='existing_video', done=0, total=0,
                           existing_done=0, existing_total=0)
            return details

        try:
            await ensure_running()
            list_limit = (job['latest_limit'] if scope == 'latest' else job['existing_limit'] if scope == 'history'
                          else max(job['latest_limit'], job['existing_limit']))
            bvids = await retry_read(lambda: bili_service.read_latest_video_ids(job['uid'], list_limit),
                                    ensure_running, details, lambda: checkpoint(job, details), 'latest_list')
            await ensure_running()
        except SyncStopped:
            raise
        except Exception as exc:
            if scope == 'history':
                details['history'] = 'failed'
            else:
                details['latest'] = 'failed'
                if scope == 'all':
                    details['history'] = 'skipped'
            details['errors'].append({'step': 'video' if scope == 'history' else 'latest', 'message': str(exc.detail) if isinstance(exc, HTTPException) else str(exc)})
            return details

        latest_bvids = bvids[:job['latest_limit']] if scope != 'history' else []
        history_bvids = bvids[:job['existing_limit']]
        if scope != 'history':
            details.update(stage='latest_video', done=0, total=len(latest_bvids),
                           latest_done=0, latest_total=len(latest_bvids))
        await checkpoint(job, details)
        saved_bvids = set()
        latest_failures = 0
        consecutive_errors = 0
        for index, bvid in enumerate(latest_bvids, 1):
            details['current_bvid'] = bvid
            await checkpoint(job, details)
            try:
                await read_and_save(bvid)
                saved_bvids.add(bvid)
                details['imported_or_updated'] += 1
                consecutive_errors = 0
            except SyncStopped:
                raise
            except Exception as exc:
                latest_failures += 1
                consecutive_errors += 1
                details['errors'].append({'step': 'latest_video', 'bvid': bvid,
                    'message': str(exc.detail) if isinstance(exc, HTTPException) else str(exc)})
            details['done'] = details['latest_done'] = index
            await checkpoint(job, details)
            if consecutive_errors >= 3:
                details['errors'].append({'step': 'scheduler', 'message': '连续 3 条视频失败，停止本次更新以降低请求量'})
                details['latest'] = 'partial'
                if scope == 'all':
                    details['history'] = 'skipped'
                return details

        if scope != 'history':
            async with SessionLocal() as db:
                await lock(db)
                if not await valid(db, job):
                    raise SyncStopped('任务已停止')
                creator = await db.get(WorkCreator if job['space'] == 'work' else BenchmarkCreator, job['creator_id'])
                if not creator:
                    raise SyncStopped('作者已删除')
                creator.videos_synced_at = utcnow()
                await db.commit()
            details['latest'] = 'partial' if latest_failures else 'ok'
        if scope == 'latest':
            return details
        details.update(history='running' if job['existing_limit'] else 'skipped',
                       stage='existing_video', current_bvid=None, done=0, total=len(history_bvids),
                       existing_done=0, existing_total=len(history_bvids))
        await checkpoint(job, details)
        if not job['existing_limit']:
            return details

        history_failures = 0
        consecutive_errors = 0
        for index, bvid in enumerate(history_bvids, 1):
            await ensure_running()
            details['current_bvid'] = bvid
            await checkpoint(job, details)
            try:
                if bvid in saved_bvids:
                    details['history_reused'] += 1
                else:
                    await read_and_save(bvid)
                    details['refreshed'] += 1
                consecutive_errors = 0
            except SyncStopped:
                raise
            except Exception as exc:
                history_failures += 1
                consecutive_errors += 1
                details['errors'].append({'step': 'video', 'bvid': bvid,
                    'message': str(exc.detail) if isinstance(exc, HTTPException) else str(exc)})
            details['done'] = details['existing_done'] = index
            await checkpoint(job, details)
            if consecutive_errors >= 3:
                details['errors'].append({'step': 'scheduler', 'message': '连续 3 条视频失败，停止本次更新以降低请求量'})
                break
        details['history'] = 'partial' if history_failures else 'ok'
        return details
    except (asyncio.CancelledError, SyncStopped) as exc:
        interrupted = True
        details['errors'].append({'step': 'scheduler', 'message': str(exc) or '服务停止，同步中断'})
        for key in ('profile', 'latest', 'history'):
            if details[key] == 'running':
                details[key] = 'interrupted'
            elif details[key] == 'pending':
                details[key] = 'skipped'
        if isinstance(exc, asyncio.CancelledError):
            raise
        return details
    except Exception as exc:
        for key in ('profile', 'latest', 'history'):
            if details[key] == 'running':
                details[key] = 'failed'
            elif details[key] == 'pending':
                details[key] = 'skipped'
        details['errors'].append({'step': 'scheduler', 'message': str(exc.detail) if isinstance(exc, HTTPException) else str(exc)})
        logger.exception('定期同步任务异常 space=%s uid=%s run=%s', job['space'], job['uid'], job['id'])
        return details
    finally:
        details['retry'] = None
        async with SessionLocal() as db:
            await lock(db)
            run = await db.get(AutoSyncRun, job['id'])
            config = await db.get(AutoSyncConfig, 1)
            if run and run.status == 'running':
                run.status = 'interrupted' if interrupted else 'partial' if details['errors'] else 'success'
                run.finished_at, run.details = utcnow(), details
            task = await db.get(AutoSyncTask, job['task_id']) if job.get('task_id') else None
            if task and task.status == 'running' and task.run_id == job['id']:
                task.status = 'interrupted' if interrupted else 'partial' if details['errors'] else 'success'
                task.finished_at, task.details = utcnow(), details
                await db.flush()
                if not await db.scalar(select(AutoSyncTask.id).where(AutoSyncTask.cycle_id == task.cycle_id,
                    AutoSyncTask.status.in_(('pending', 'running'))).limit(1)):
                    cycle = await db.get(AutoSyncCycle, task.cycle_id)
                    if cycle and cycle.status == 'running':
                        cycle.status, cycle.finished_at = 'finished', utcnow()
            manual = await db.get(ManualSyncTask, job['manual_task_id']) if job.get('manual_task_id') else None
            if manual and manual.status == 'running' and manual.run_id == job['id']:
                manual.status = 'interrupted' if interrupted else 'partial' if details['errors'] else 'success'
                manual.finished_at, manual.details = utcnow(), details
            if config and config.lease_id == job['id']:
                config.lease_id = config.lease_until = None
                if not job.get('manual'):
                    config.next_run = utcnow() + timedelta(seconds=config.spacing_seconds)
            await db.commit()
        logger.info('定期同步完成 space=%s uid=%s profile=%s latest=%s history=%s refreshed=%s errors=%s',
                    job['space'], job['uid'], details['profile'], details['latest'], details['history'],
                    details['refreshed'], len(details['errors']))

async def loop():
    while True:
        try:
            job = await claim()
            if job:
                logger.info('定期同步开始 space=%s uid=%s run=%s', job['space'], job['uid'], job['id'])
                await run_job(job)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception('定期同步调度失败')
        await asyncio.sleep(10)


def start():
    global _worker
    _worker = asyncio.create_task(loop())


async def stop():
    global _worker
    if _worker:
        _worker.cancel()
        await asyncio.gather(_worker, return_exceptions=True)
        _worker = None
