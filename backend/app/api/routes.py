import asyncio
from copy import deepcopy
import json
import logging
import secrets
from contextlib import suppress
from datetime import datetime, timedelta
from ipaddress import ip_address
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID, uuid4

from anyio import CancelScope
from pydantic import BaseModel, ConfigDict, Field
from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, HTMLResponse, PlainTextResponse, StreamingResponse
from app.db import SessionLocal
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.concurrency import run_in_threadpool

from app.auth import Actor, Admin, COOKIE, DB, check_password, current_user, hash_password, token_hash
from app.config import settings
from app.models import AutoSyncConfig, AutoSyncCycle, AutoSyncRun, AutoSyncTask, ManualSyncTask, ProxyConfig, ProxyEndpoint, ProxySubscription
from app.models import MatrixGroup
from app.models import BenchmarkCategory, BenchmarkCreator, BenchmarkVideo, BenchmarkVideoCategory, QwenConfig, Session, StandaloneSkill, TaskLink, User, VideoTask, WorkCreator, WorkCreatorCategory, WorkVideo, WorkVideoCategory, utcnow
from app.schemas import MatrixCreate, MatrixMembers
from app.schemas import CreatorRefresh
from app.schemas import RuntimeLogConfigInput, DebugClaim, PublicClaim, DownloadClick, BenchmarkVideoBatchImport, CategoryInput, CategoryUpdate, CreatorImport, CreatorInput, CreatorUpdate, Login, QwenConfigInput, QwenConfigUpdate, TaskCollection, TaskInput, TaskUpdate, UserInput, UserUpdate, VideoImport, VideoInput, VideoLinkImport, VideoUpdate
from app.services.public_images import thumbnail
from app.services import bili_service, skill_service, resource_entry_service, resource_phrase_service, runtime_logs, growth_service

router = APIRouter()
Space = Literal['work', 'benchmark']
Page = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]

class StandaloneSkillInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default='', max_length=2000)
    instruction: str = Field(min_length=1, max_length=20000)
    duration_seconds: int | None = Field(default=None, ge=60, le=3153600000, strict=True)


def standalone_output(row):
    return {'id': str(row.id), 'name': row.name, 'description': row.description,
            'read_count': row.read_count, 'last_read_at': row.last_read_at,
            'expires_at': row.expires_at,
            'expired': row.expires_at is not None and row.expires_at <= int(datetime.now().timestamp()),
            'url': f'{settings.skill_public_origin}/s/standalone/{row.token}'}


@router.get('/api/work/skills')
async def list_standalone_skills(actor: Actor, db: DB):
    rows = (await db.scalars(select(StandaloneSkill).where(StandaloneSkill.owner_id == actor.id)
                            .order_by(StandaloneSkill.created_at.desc()))).all()
    return [standalone_output(row) for row in rows]


@router.post('/api/work/skills')
async def create_standalone_skill(payload: StandaloneSkillInput, actor: Actor, db: DB):
    skill_service.require_configuration()
    expires = int(datetime.now().timestamp()) + payload.duration_seconds if payload.duration_seconds else None
    row = StandaloneSkill(owner_id=actor.id, token=secrets.token_urlsafe(32), name=payload.name,
                          description=payload.description, instruction=payload.instruction, expires_at=expires)
    db.add(row)
    await db.commit()
    return standalone_output(row)


async def owned_standalone(skill_id, actor, db):
    row = await db.scalar(select(StandaloneSkill).where(StandaloneSkill.id == skill_id,
                                                       StandaloneSkill.owner_id == actor.id))
    if row is None:
        raise HTTPException(404, 'Skill link not found')
    return row


@router.delete('/api/work/skills/{skill_id}')
async def delete_standalone_skill(skill_id: UUID, actor: Actor, db: DB):
    row = await owned_standalone(skill_id, actor, db)
    await db.delete(row)
    await db.commit()
    return {'ok': True}


@router.post('/api/work/skills/{skill_id}/link')
async def rotate_standalone_skill_link(skill_id: UUID, actor: Actor, db: DB):
    skill_service.require_configuration()
    row = await owned_standalone(skill_id, actor, db)
    row.token = secrets.token_urlsafe(32)
    await db.commit()
    return standalone_output(row)


@router.api_route('/s/standalone/{token}', methods=['GET', 'HEAD'], include_in_schema=False)
async def read_standalone_skill(token: str, request: Request, db: DB):
    import re
    from types import SimpleNamespace
    headers = skill_service.RESPONSE_HEADERS
    row = None
    if re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        row = await db.scalar(select(StandaloneSkill).join(User, User.id == StandaloneSkill.owner_id)
                              .where(StandaloneSkill.token == token, User.enabled.is_(True)))
    if row is None or (row.expires_at is not None and row.expires_at <= int(datetime.now().timestamp())):
        request.state.skill_failure = 'standalone_missing_or_expired'
        return PlainTextResponse('404 Not Found', status_code=404, headers=headers)
    if not skill_service.matches_client_headers(request.headers):
        request.state.skill_failure = 'client_headers_unrecognized'
        config, _ = await read_qwen_config(db, row.owner_id)
        html = ('text/html' in request.headers.get('accept', '').lower()
                or request.headers.get('sec-fetch-mode', '').lower() == 'navigate'
                or request.headers.get('sec-fetch-dest', '').lower() == 'document')
        content = '' if request.method == 'HEAD' else skill_service.render_client_guidance(config, html=html)
        return HTMLResponse(content, headers=headers) if html else PlainTextResponse(content, media_type='text/markdown', headers=headers)
    task = SimpleNamespace(instruction=row.instruction, skill_name=row.name,
                           skill_description=row.description, description='', links=[])
    content = '' if request.method == 'HEAD' else skill_service.render_markdown(task, '')
    if request.method == 'GET':
        await db.execute(update(StandaloneSkill).where(StandaloneSkill.id == row.id)
                         .values(read_count=StandaloneSkill.read_count + 1, last_read_at=utcnow()))
        await db.commit()
    return PlainTextResponse(content, media_type='text/markdown', headers=headers)


class AutoSyncPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool
    account_interval_hours: int = Field(ge=1, le=168, strict=True)
    video_interval_hours: int = Field(ge=1, le=720, strict=True)
    spacing_seconds: int = Field(ge=10, le=3600, strict=True)
    latest_limit: int = Field(ge=1, le=20, strict=True)
    existing_limit: int = Field(ge=0, le=2147483647, strict=True)


@router.get('/api/system/auto-sync')
async def get_auto_sync(actor: Admin, db: DB, page: Page = 1, page_size: Size = 20):
    from app.services import auto_sync
    config = await db.get(AutoSyncConfig, 1)
    total = await db.scalar(select(func.count()).select_from(AutoSyncRun))
    runs = (await db.scalars(select(AutoSyncRun).order_by(AutoSyncRun.created_at.desc(), AutoSyncRun.id.desc())
                             .offset((page - 1) * page_size).limit(page_size))).all()
    return {'config': auto_sync.public_config(config), 'runs': [encode(row) for row in runs],
            'total': total, 'page': page, 'page_size': page_size}


@router.get('/api/system/auto-sync/cycle')
async def get_auto_sync_cycle(actor: Admin, db: DB, page: Page = 1, page_size: Size = 20, all_tasks: bool = False):
    cycle = await db.scalar(select(AutoSyncCycle).order_by(AutoSyncCycle.created_at.desc(), AutoSyncCycle.id.desc()).limit(1))
    if not cycle:
        return {'cycle': None, 'items': [], 'counts': {}, 'total': 0, 'page': page, 'page_size': page_size}
    counts = dict((await db.execute(select(AutoSyncTask.status, func.count()).where(AutoSyncTask.cycle_id == cycle.id)
                                   .group_by(AutoSyncTask.status))).all())
    statement = select(AutoSyncTask).where(AutoSyncTask.cycle_id == cycle.id).order_by(AutoSyncTask.position)
    if not all_tasks:
        statement = statement.offset((page - 1) * page_size).limit(page_size)
    tasks = (await db.scalars(statement)).all()
    return {'cycle': encode(cycle), 'items': [encode(task) for task in tasks], 'counts': counts,
            'total': sum(counts.values()), 'page': page, 'page_size': page_size}


@router.get('/api/system/auto-sync/accounts')
async def get_auto_sync_accounts(actor: Admin, db: DB):
    config = await db.get(AutoSyncConfig, 1)
    interval = timedelta(hours=config.account_interval_hours if config else 12)
    cycle = await db.scalar(select(AutoSyncCycle).order_by(AutoSyncCycle.created_at.desc(), AutoSyncCycle.id.desc()).limit(1))
    ranked = select(AutoSyncTask.id, func.row_number().over(
        partition_by=(AutoSyncTask.space, AutoSyncTask.creator_id),
        order_by=(AutoSyncTask.created_at.desc(), AutoSyncTask.id.desc())).label('rank')).subquery()
    latest_tasks = (await db.scalars(select(AutoSyncTask).where(
        AutoSyncTask.id.in_(select(ranked.c.id).where(ranked.c.rank == 1))))).all()
    task_map = {(task.space, task.creator_id): task for task in latest_tasks}
    manual_ranked = select(ManualSyncTask.id, func.row_number().over(
        partition_by=(ManualSyncTask.space, ManualSyncTask.creator_id),
        order_by=(ManualSyncTask.created_at.desc(), ManualSyncTask.id.desc())).label('rank')).subquery()
    manual_tasks = (await db.scalars(select(ManualSyncTask).where(
        ManualSyncTask.id.in_(select(manual_ranked.c.id).where(manual_ranked.c.rank == 1))))).all()
    manual_map = {(task.space, task.creator_id): task for task in manual_tasks}
    work_counts = dict((await db.execute(select(WorkVideo.creator_id, func.count()).group_by(WorkVideo.creator_id))).all())
    benchmark_counts = dict((await db.execute(select(BenchmarkVideo.creator_id, func.count()).group_by(BenchmarkVideo.creator_id))).all())
    work_rows = (await db.execute(select(WorkCreator, User.name).join(User, User.id == WorkCreator.user_id)
                                  .where(User.enabled.is_(True)))).all()
    benchmark_rows = (await db.scalars(select(BenchmarkCreator))).all()
    accounts = []
    for space, creator, owner_name, counts in [
        *(('work', row, name, work_counts) for row, name in work_rows),
        *(('benchmark', row, None, benchmark_counts) for row in benchmark_rows),
    ]:
        task = task_map.get((space, creator.id))
        manual = manual_map.get((space, creator.id))
        in_cycle = bool(task and cycle and task.cycle_id == cycle.id)
        accounts.append({'id': str(creator.id), 'space': space, 'creator_uid': creator.uid,
                         'creator_name': creator.name, 'owner_id': creator.user_id if space == 'work' else None,
                         'owner_name': owner_name, 'video_count': counts.get(creator.id, 0),
                         'profile_synced_at': creator.profile_synced_at, 'videos_synced_at': creator.videos_synced_at,
                         'next_due_at': creator.auto_sync_attempt_at + interval if creator.auto_sync_attempt_at else None,
                         'status': task.status if in_cycle else 'waiting',
                         'position': task.position if in_cycle else None,
                         'cycle_id': str(task.cycle_id) if in_cycle else None,
                         'details': task.details if task else {},
                         'manual': encode(manual) if manual else None,
                         'task_updated_at': task.updated_at if task else None,
                         'last_status': task.status if task else None,
                         'last_finished_at': task.finished_at if task else None})
    accounts.sort(key=lambda item: (item['position'] is None, item['position'] if item['position'] is not None else 0,
                                    item['space'], item['creator_name'], item['id']))
    return {'items': accounts}


class ManualSyncPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    scope: Literal['all', 'profile', 'latest', 'history']


@router.post('/api/system/auto-sync/reset')
async def reset_auto_sync(actor: Admin, db: DB):
    from app.services import auto_sync
    await auto_sync.lock(db)
    config = await db.get(AutoSyncConfig, 1)
    if not config:
        config = AutoSyncConfig(id=1)
        db.add(config)
        await db.flush()
    now = utcnow()
    work_ids = (await db.execute(update(WorkCreator).values(auto_sync_attempt_at=now).returning(WorkCreator.id))).scalars().all()
    benchmark_ids = (await db.execute(update(BenchmarkCreator).values(auto_sync_attempt_at=now).returning(BenchmarkCreator.id))).scalars().all()
    cycles = (await db.scalars(select(AutoSyncCycle).where(AutoSyncCycle.status == 'running'))).all()
    skipped = 0
    for cycle in cycles:
        tasks = (await db.scalars(select(AutoSyncTask).where(AutoSyncTask.cycle_id == cycle.id,
                                                             AutoSyncTask.status == 'pending'))).all()
        for task in tasks:
            task.status, task.finished_at = 'skipped', now
            task.details = {'errors': [{'step': 'scheduler', 'message': '管理员重置同步时间，本轮等待任务已跳过'}]}
        skipped += len(tasks)
        await db.flush()
        running = await db.scalar(select(AutoSyncTask.id).where(AutoSyncTask.cycle_id == cycle.id,
                                                                 AutoSyncTask.status == 'running').limit(1))
        if not running:
            cycle.status, cycle.finished_at = 'finished', now
    config.next_run = now + timedelta(seconds=config.spacing_seconds)
    await db.commit()
    logging.getLogger('app.runtime').info('定期同步时间已重置 admin=%s at=%s work=%s benchmark=%s skipped=%s',
                                         actor.id, now.isoformat(), len(work_ids), len(benchmark_ids), skipped)
    return {'reset_at': now, 'next_due_at': now + timedelta(hours=config.account_interval_hours),
            'work_count': len(work_ids), 'benchmark_count': len(benchmark_ids), 'skipped_count': skipped}


@router.post('/api/system/auto-sync/accounts/{space}/{identity}/run', status_code=202)
async def enqueue_manual_sync(space: Space, identity: UUID, payload: ManualSyncPayload, actor: Admin, db: DB):
    from app.services import auto_sync
    await auto_sync.lock(db)
    config = await db.get(AutoSyncConfig, 1)
    if not config:
        config = AutoSyncConfig(id=1)
        db.add(config)
        await db.flush()
    creator = await db.get(WorkCreator if space == 'work' else BenchmarkCreator, identity)
    if not creator:
        raise HTTPException(404, '账号不存在')
    owner = await db.get(User, creator.user_id) if space == 'work' else None
    if space == 'work' and (not owner or not owner.enabled):
        raise HTTPException(409, '账号所属用户已停用')
    if payload.scope == 'history' and config.existing_limit == 0:
        raise HTTPException(409, '历史视频数量为 0，请先在设置中调整')
    existing = await db.scalar(select(ManualSyncTask).where(ManualSyncTask.space == space,
        ManualSyncTask.creator_id == identity, ManualSyncTask.status.in_(('pending', 'running'))).limit(1))
    if existing:
        raise HTTPException(409, '该账号已有手动同步任务正在排队或执行')
    task = ManualSyncTask(space=space, creator_id=creator.id, creator_uid=creator.uid, creator_name=creator.name,
                          owner_id=creator.user_id if owner else None, owner_name=owner.name if owner else None,
                          requested_by=actor.id, requested_by_name=actor.name, scope=payload.scope,
                          status='pending', details={'source': 'manual', 'scope': payload.scope})
    db.add(task)
    await db.flush()
    result = encode(task)
    await db.commit()
    logging.getLogger('app.runtime').info('手动同步已排队 admin=%s space=%s uid=%s scope=%s task=%s',
                                         actor.id, space, creator.uid, payload.scope, task.id)
    return result


@router.put('/api/system/auto-sync')
async def put_auto_sync(payload: AutoSyncPayload, actor: Admin, db: DB):
    from app.services import auto_sync
    await auto_sync.lock(db)
    config = await db.get(AutoSyncConfig, 1)
    if not config:
        config = AutoSyncConfig(id=1)
        db.add(config)
    was_enabled = bool(config.enabled)
    for name, value in payload.model_dump().items():
        setattr(config, name, value)
    if was_enabled and not config.enabled:
        config.generation = (config.generation or 0) + 1
    if config.enabled and not was_enabled:
        config.next_run = None
    await db.commit()
    logging.getLogger('app.runtime').info('定期同步配置已更新 admin=%s settings=%s', actor.id, payload.model_dump())
    return auto_sync.public_config(config)


def encode(row):
    data = {column.name: getattr(row, column.name) for column in row.__table__.columns if column.name not in ('original_tasks', 'password_hash', 'token_hash', 'user_id')}
    if isinstance(row, (WorkCreator, BenchmarkCreator, WorkVideo, BenchmarkVideo)):
        data['category_ids'] = sorted((item.id for item in row.categories), key=str)
    if isinstance(row, VideoTask):
        data['links'] = [encode(link) for link in row.links]
    return data


async def listing(db, statement, page, page_size):
    total = await db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    model = statement.column_descriptions[0]['entity']
    order = (model.created_at.desc(), model.id.desc())
    if model is VideoTask:
        order = (model.position, model.id)
    rows = (await db.scalars(statement.order_by(*order).offset((page - 1) * page_size).limit(page_size))).all()
    return {'items': [encode(row) for row in rows], 'total': total, 'page': page, 'page_size': page_size}


async def lookup(db, model, identity, actor, lock=False):
    statement = select(model).where(model.id == identity)
    if model in (WorkCreator, WorkVideo, WorkCreatorCategory, WorkVideoCategory):
        statement = statement.where(model.user_id == actor.id)
    if lock:
        statement = statement.with_for_update()
    row = await db.scalar(statement)
    if row is None:
        raise HTTPException(404, '资源不存在')
    return row


def version_check(row, version):
    if row.version != version:
        raise HTTPException(409, '版本冲突，请重新读取后重试')


async def finish(db, row):
    await db.flush()
    await db.refresh(row)
    data = encode(row)
    await db.commit()
    return data


def category_model(space, kind):
    return {('work', 'creator'): WorkCreatorCategory, ('work', 'video'): WorkVideoCategory,
            ('benchmark', 'creator'): BenchmarkCategory, ('benchmark', 'video'): BenchmarkVideoCategory}[(space, kind)]


async def categories_for(db, ids, space, kind, actor):
    ids = set(ids)
    model = category_model(space, kind)
    statement = select(model).where(model.id.in_(ids))
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    categories = list((await db.scalars(statement.with_for_update())).all())
    if len(categories) != len(ids):
        raise HTTPException(422, '分类不存在')
    return categories


async def import_lock(db, key):
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


@router.get('/health')
async def health():
    return {'status': 'ok'}


@router.post('/api/auth/login')
async def login(payload: Login, db: DB, response: Response):
    user = await db.scalar(select(User).where(User.email == payload.email.strip().casefold()))
    encoded = user.password_hash if user else await run_in_threadpool(hash_password, secrets.token_urlsafe(32))
    valid = await run_in_threadpool(check_password, payload.password, encoded)
    if not user or not user.enabled or not valid:
        raise HTTPException(401, '邮箱或密码不正确')
    token = secrets.token_urlsafe(32)
    lifetime = timedelta(days=settings.session_days) if payload.remember else timedelta(hours=12)
    db.add(Session(user_id=user.id, token_hash=token_hash(token), expires_at=utcnow() + lifetime))
    await db.commit()
    response.set_cookie(COOKIE, token, httponly=True, secure=settings.session_secure, samesite='lax', path='/', max_age=int(lifetime.total_seconds()) if payload.remember else None)
    response.headers['Cache-Control'] = 'no-store'
    return encode(user)


@router.get('/api/auth/me')
async def me(actor: Actor):
    return encode(actor)


@router.post('/api/auth/logout', status_code=204)
async def logout(request: Request, response: Response, actor: Actor, db: DB):
    session = await db.scalar(select(Session).where(Session.token_hash == token_hash(request.cookies.get(COOKIE, ''))).with_for_update())
    if session:
        session.revoked_at = utcnow()
    await db.commit()
    response.delete_cookie(COOKIE, path='/', secure=settings.session_secure, httponly=True, samesite='lax')


@router.get('/api/system/runtime-logs')
async def runtime_log_entries(actor: Admin,
                              level: Literal['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'] | None = None,
                              page: Page = 1, page_size: Size = 50):
    return await run_in_threadpool(runtime_logs.recent_logs, level, page, page_size)


@router.delete('/api/system/runtime-logs')
async def clear_runtime_log_entries(actor: Admin):
    deleted_batches = await run_in_threadpool(runtime_logs.clear_logs)
    return {'deleted_batches': deleted_batches}


class ProxyImportPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=200000)


class ProxyConfigPayload(BaseModel):
    enabled: bool
    scheduled: bool
    interval_minutes: int = Field(ge=5, le=1440, strict=True)
    proxy_parallel: int = Field(default=3, ge=1, strict=True)
    proxy_global_slots: int = Field(default=12, ge=1, strict=True)
    yt_dlp_workers: int = Field(default=3, ge=1, strict=True)
    measurement_concurrency: int = Field(default=20, ge=1, strict=True)
    subscription_fetch_count: int = Field(default=20, ge=1, le=20, strict=True)


class ProxyEnabledPayload(BaseModel):
    enabled: bool


@router.get('/api/system/proxies')
async def list_proxies(actor: Admin, db: DB):
    from app.services import proxy_pool
    config = await proxy_pool.get_config(db)
    rows = (await db.scalars(select(ProxyEndpoint).order_by(*proxy_pool.priority_order()))).all()
    return {'config': proxy_pool.public_config(config),
            'items': [proxy_pool.public_endpoint(row) for row in rows],
            'routing': '代理池关闭，直连' if not config or not config.enabled else (
                '最近一次走代理' if config.last_route == 'proxy' else
                '最近一次直连' if config.last_route == 'direct' else '尚无拉取记录')}


@router.put('/api/system/proxies/config')
async def save_proxy_config(payload: ProxyConfigPayload, actor: Admin, db: DB):
    from app.services import proxy_pool
    await proxy_pool.lock(db)
    config = await proxy_pool.get_config(db)
    if not config:
        config = ProxyConfig(id=1, last_route='')
        db.add(config)
    config.enabled, config.scheduled, config.interval_minutes = payload.enabled, payload.scheduled, payload.interval_minutes
    for name in ('proxy_parallel', 'proxy_global_slots', 'yt_dlp_workers', 'measurement_concurrency', 'subscription_fetch_count'):
        setattr(config, name, getattr(payload, name))
    config.next_check = None
    await db.commit()
    proxy_pool.apply_measurement_concurrency(config.measurement_concurrency)
    proxy_pool.apply_subscription_fetch_count(config.subscription_fetch_count)
    bili_service.apply_concurrency(proxy_pool.public_config(config))
    await bili_service.invalidate_proxy_clients()
    return proxy_pool.public_config(config)


_proxy_import_jobs = {}
_proxy_import_tasks = set()


async def _import_proxy_entries(text: str, db, job_id: str | None = None):
    from app.services import proxy_pool
    lines = [(index, line.strip()) for index, line in enumerate(text.splitlines(), 1) if line.strip()]
    if len(lines) > 1000:
        raise HTTPException(422, '每次最多导入 1000 条')

    def update_job(**values):
        if job_id and job_id in _proxy_import_jobs:
            _proxy_import_jobs[job_id].update(values)

    update_job(stage='preparing', done=0, total=len(lines))
    await proxy_pool.lock(db)
    existing_count = (await db.scalar(select(func.count()).select_from(ProxyEndpoint))) + (await db.scalar(select(func.count()).select_from(ProxySubscription)))
    if not proxy_pool.key_path().exists() and existing_count:
        raise HTTPException(503, '代理密钥缺失，请恢复密钥备份')
    encryptor = proxy_pool.cipher(create=True)
    parsed = []
    for index, line in lines:
        try:
            value, display = proxy_pool.parse_proxy(line)
            parsed.append((index, value, display))
        except ValueError:
            parsed.append((index, None, None))
    fingerprints = {value: proxy_pool.fingerprint(value) for _, value, _ in parsed if value is not None}
    existing_fingerprints = set((await db.scalars(select(ProxyEndpoint.fingerprint).where(
        ProxyEndpoint.fingerprint.in_(fingerprints.values())))).all())
    await db.commit()
    to_measure = [value for value, fp in fingerprints.items() if fp not in existing_fingerprints]
    update_job(stage='testing', done=0, total=len(to_measure))
    measurements = await proxy_pool.measure_many_with_fallback(
        to_measure,
        progress=lambda done, total: update_job(stage='testing', done=done, total=total),
    )
    await proxy_pool.lock(db)
    results = []
    counts = {'imported': 0, 'duplicate': 0, 'failed': 0, 'invalid': 0}
    update_job(stage='saving', done=0, total=len(lines), **counts)
    for index, value, display in parsed:
        if value is None:
            results.append({'line': index, 'status': 'invalid', 'message': '格式无效'})
            counts['invalid'] += 1
        else:
            original_fingerprint = fingerprints[value]
            existing = await db.scalar(select(ProxyEndpoint).where(ProxyEndpoint.fingerprint == original_fingerprint))
            if existing:
                existing.manual = True
                results.append({'line': index, 'status': 'duplicate', 'display': display})
                counts['duplicate'] += 1
            else:
                checked = measurements.get(value)
                if not checked or checked[2][0] != 'ok':
                    measurement = checked[2] if checked else None
                    results.append({'line': index, 'status': 'failed', 'display': display,
                                    'message': measurement[2] if measurement else '代理已更改，请重新导入'})
                    counts['failed'] += 1
                else:
                    working_value, working_display, measurement = checked
                    working_fingerprint = proxy_pool.fingerprint(working_value)
                    existing_working = await db.scalar(select(ProxyEndpoint).where(
                        ProxyEndpoint.fingerprint == working_fingerprint).with_for_update())
                    if existing_working:
                        existing_working.manual = True
                        results.append({'line': index, 'status': 'duplicate', 'display': working_display})
                        counts['duplicate'] += 1
                    else:
                        db.add(ProxyEndpoint(fingerprint=working_fingerprint, display=working_display,
                                             encrypted_url=encryptor.encrypt(working_value.encode()).decode(),
                                             enabled=True, status='ok', latency_ms=measurement[1], rank_latency_ms=measurement[1], checked_at=utcnow(), error=''))
                        await db.flush()
                        results.append({'line': index, 'status': 'imported', 'display': working_display})
                        counts['imported'] += 1
        update_job(stage='saving', done=len(results), total=len(lines), **counts)
    await db.commit()
    return {'results': results}


async def _run_proxy_import_job(identity: str, text: str):
    from app.services import proxy_pool
    try:
        async with proxy_pool.SessionLocal() as db:
            result = await _import_proxy_entries(text, db, identity)
        if identity in _proxy_import_jobs:
            _proxy_import_jobs[identity].update(stage='complete', status='complete', done=len(result['results']),
                                                results=result['results'])
    except HTTPException as exc:
        if identity in _proxy_import_jobs:
            _proxy_import_jobs[identity].update(stage='complete', status='failed', error=str(exc.detail))
    except Exception:
        logging.getLogger('app.runtime').exception('代理批量导入后台任务失败')
        if identity in _proxy_import_jobs:
            _proxy_import_jobs[identity].update(stage='complete', status='failed', error='导入任务失败，请检查后端日志')


async def _start_proxy_import_job(text: str):
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) > 1000:
        raise HTTPException(422, '每次最多导入 1000 条')
    now = monotonic()
    for identity, job in list(_proxy_import_jobs.items()):
        if job['status'] != 'running' and now - job['created_at'] > 3600:
            _proxy_import_jobs.pop(identity, None)
    identity = str(uuid4())
    _proxy_import_jobs[identity] = {
        'id': identity, 'status': 'running', 'stage': 'queued', 'done': 0, 'total': len(lines),
        'imported': 0, 'duplicate': 0, 'failed': 0, 'invalid': 0, 'results': [], 'created_at': now,
    }
    task = asyncio.create_task(_run_proxy_import_job(identity, text))
    _proxy_import_tasks.add(task)
    task.add_done_callback(_proxy_import_tasks.discard)
    return identity


@router.post('/api/system/proxies/import')
async def import_proxies(payload: ProxyImportPayload, actor: Admin, db: DB, background: bool = False):
    if background:
        identity = await _start_proxy_import_job(payload.text)
        return JSONResponse({'id': identity}, status_code=202)
    return await _import_proxy_entries(payload.text, db)


@router.get('/api/system/proxies/import/{identity}')
async def proxy_import_status(identity: UUID, actor: Admin):
    job = _proxy_import_jobs.get(str(identity))
    if not job:
        raise HTTPException(404, '导入任务不存在或已过期')
    snapshot = deepcopy(job)
    snapshot.pop('created_at', None)
    if snapshot['status'] == 'running':
        snapshot['results'] = []
    return snapshot


class SubscriptionCreatePayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    url: str = Field(min_length=1, max_length=4096)
    interval_minutes: int = Field(ge=5, le=10080, strict=True)


class SubscriptionUpdatePayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool
    interval_minutes: int = Field(ge=5, le=10080, strict=True)


@router.get('/api/system/proxies/subscriptions')
async def list_proxy_subscriptions(actor: Admin, db: DB):
    from app.services import proxy_pool
    rows = (await db.scalars(select(ProxySubscription).order_by(ProxySubscription.created_at.desc()))).all()
    return {'items': [proxy_pool.public_subscription(row) for row in rows]}


@router.post('/api/system/proxies/subscriptions', status_code=201)
async def create_proxy_subscription(payload: SubscriptionCreatePayload, actor: Admin, db: DB):
    from app.services import proxy_pool
    try:
        _, _, _, display = proxy_pool.parse_subscription_url(payload.url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    await proxy_pool.lock(db)
    existing_count = (await db.scalar(select(func.count()).select_from(ProxyEndpoint))) + (await db.scalar(select(func.count()).select_from(ProxySubscription)))
    if not proxy_pool.key_path().exists() and existing_count:
        raise HTTPException(503, '代理密钥缺失，请恢复密钥备份')
    encryptor = proxy_pool.cipher(create=True)
    fp = proxy_pool.fingerprint(payload.url)
    if await db.scalar(select(ProxySubscription.id).where(ProxySubscription.url_fingerprint == fp)):
        raise HTTPException(409, '该订阅已存在')
    row = ProxySubscription(encrypted_url=encryptor.encrypt(payload.url.encode()).decode(),
        url_fingerprint=fp, display=display, enabled=True, interval_minutes=payload.interval_minutes, last_result='等待更新')
    db.add(row)
    await db.commit()
    return proxy_pool.public_subscription(row)


@router.put('/api/system/proxies/subscriptions/{identity}')
async def update_proxy_subscription(identity: UUID, payload: SubscriptionUpdatePayload, actor: Admin, db: DB):
    from app.services import proxy_pool
    await proxy_pool.lock(db)
    row = await db.get(ProxySubscription, identity)
    if not row:
        raise HTTPException(404, '订阅不存在')
    row.enabled, row.interval_minutes = payload.enabled, payload.interval_minutes
    row.next_update = utcnow() + timedelta(minutes=payload.interval_minutes) if payload.enabled else None
    row.lease_id = row.lease_until = None
    await db.commit()
    return proxy_pool.public_subscription(row)


@router.delete('/api/system/proxies/subscriptions/{identity}', status_code=204)
async def delete_proxy_subscription(identity: UUID, actor: Admin, db: DB):
    from app.services import proxy_pool
    await proxy_pool.lock(db)
    row = await db.get(ProxySubscription, identity)
    if not row:
        raise HTTPException(404, '订阅不存在')
    await db.delete(row)
    await db.flush()
    removed = await proxy_pool.cleanup_orphans(db)
    await db.commit()
    for endpoint_id in removed:
        await bili_service.invalidate_proxy_client(str(endpoint_id))
    return Response(status_code=204)


@router.post('/api/system/proxies/subscriptions/{identity}/refresh')
async def refresh_proxy_subscription(identity: UUID, actor: Admin, db: DB, stream: bool = False):
    from app.services import proxy_pool
    if stream:
        if not await db.get(ProxySubscription, identity):
            raise HTTPException(404, '订阅不存在')
        await db.rollback()
        queue = asyncio.Queue()
        proxy_pool.start_subscription_refresh(identity, queue.put_nowait)

        async def events():
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=10)
                except asyncio.TimeoutError:
                    yield ': keepalive\n\n'
                    continue
                yield f'data: {json.dumps(event, ensure_ascii=False)}\n\n'
                if event.get('stage') == 'complete':
                    break

        return StreamingResponse(events(), media_type='text/event-stream',
            headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})
    result = await proxy_pool.refresh_subscription(identity)
    if result is None:
        raise HTTPException(404, '订阅不存在')
    return result


@router.patch('/api/system/proxies/{identity}')
async def update_proxy(identity: UUID, payload: ProxyEnabledPayload, actor: Admin, db: DB):
    from app.services import proxy_pool
    await proxy_pool.lock(db)
    row = await db.get(ProxyEndpoint, identity)
    if not row:
        raise HTTPException(404, '代理不存在')
    row.enabled = payload.enabled
    await db.commit()
    await bili_service.invalidate_proxy_client(str(identity))
    return proxy_pool.public_endpoint(row)


@router.delete('/api/system/proxies/{identity}', status_code=204)
async def delete_proxy(identity: UUID, actor: Admin, db: DB):
    from app.services import proxy_pool
    await proxy_pool.lock(db)
    row = await db.get(ProxyEndpoint, identity)
    if not row:
        raise HTTPException(404, '代理不存在')
    await db.delete(row)
    await db.commit()
    await bili_service.invalidate_proxy_client(str(identity))
    return Response(status_code=204)


@router.post('/api/system/proxies/{identity}/check')
async def check_proxy(identity: UUID, actor: Admin):
    from app.services import proxy_pool
    result = await proxy_pool.check_one(identity)
    if result is None:
        raise HTTPException(404, '代理不存在或已更改')
    return result


@router.get('/api/system/runtime-logs/config')
async def get_runtime_log_config(actor: Admin):
    try:
        return await run_in_threadpool(runtime_logs.read_config)
    except (OSError, ValueError):
        raise HTTPException(503, '日志配置读取失败，当前按关闭详细采集处理') from None


@router.put('/api/system/runtime-logs/config')
async def update_runtime_log_config(payload: RuntimeLogConfigInput, actor: Admin):
    try:
        return await run_in_threadpool(runtime_logs.save_config, payload.detailed_logging)
    except OSError:
        raise HTTPException(503, '日志配置保存失败，请重新读取后重试') from None


@router.get('/api/users')
async def users(actor: Admin, db: DB, page: Page = 1, page_size: Size = 50):
    return await listing(db, select(User), page, page_size)


@router.post('/api/users')
async def create_user(payload: UserInput, actor: Admin, db: DB):
    row = User(name=payload.name.strip(), email=payload.email.strip().casefold(), enabled=payload.enabled,
               password_hash=await run_in_threadpool(hash_password, payload.password))
    if not row.name:
        raise HTTPException(422, '姓名不能为空')
    db.add(row)
    return await finish(db, row)


@router.put('/api/users/{identity}')
async def update_user(identity: UUID, payload: UserUpdate, actor: Admin, db: DB):
    await import_lock(db, 'admin-user-state')
    row = await lookup(db, User, identity, actor, True)
    if row.updated_at != payload.updated_at:
        raise HTTPException(409, '版本冲突，请刷新后重试')
    if not payload.name.strip():
        raise HTTPException(422, '姓名不能为空')
    if row.is_admin and row.enabled and not payload.enabled:
        await import_lock(db, 'admin-user-state')
        enabled_admins = await db.scalar(select(func.count()).select_from(User).where(User.is_admin.is_(True), User.enabled.is_(True)))
        if enabled_admins <= 1:
            raise HTTPException(409, '不能停用或降权最后一位启用管理员')
    row.name, row.email, row.enabled = payload.name.strip(), payload.email.strip().casefold(), payload.enabled
    if payload.password is not None:
        row.password_hash = await run_in_threadpool(hash_password, payload.password)
    if not row.enabled or payload.password is not None:
        sessions = (await db.scalars(select(Session).where(Session.user_id == row.id))).all()
        for session in sessions:
            session.revoked_at = utcnow()
    return await finish(db, row)


async def read_qwen_config(db, user_id):
    row = await db.get(QwenConfig, user_id)
    defaults = QwenConfigInput().model_dump()
    defaults['download_url'] = settings.qwen_office_download_url
    if row is not None:
        defaults.update({key: value for key, value in row.config.items() if key in defaults and value is not None})
    return defaults, row.version if row is not None else 1


@router.get('/api/work/qwen-config')
async def get_qwen_config(actor: Actor, db: DB):
    config, version = await read_qwen_config(db, actor.id)
    return {**config, 'version': version}


@router.put('/api/work/qwen-config')
async def save_qwen_config(payload: QwenConfigUpdate, actor: Actor, db: DB):
    await import_lock(db, f'work:qwen-config:{actor.id}')
    row = await db.scalar(select(QwenConfig).where(QwenConfig.user_id == actor.id).with_for_update())
    if row is None:
        if payload.version != 1:
            raise HTTPException(409, '版本冲突，请重新读取后重试')
        config, _ = await read_qwen_config(db, actor.id)
        row = QwenConfig(user_id=actor.id, config=config, version=1)
        db.add(row)
    version_check(row, payload.version)
    row.config = {**row.config, **payload.model_dump(exclude={'version'}, exclude_unset=True)}
    row.version += 1
    await db.flush()
    config, version = await read_qwen_config(db, actor.id)
    await db.commit()
    return {**config, 'version': version}


@router.get('/api/{space}/creators')
async def creators(space: Space, actor: Actor, db: DB, page: Page = 1, page_size: Size = 50, created_by: UUID | None = None, category_id: UUID | None = None):
    model = WorkCreator if space == 'work' else BenchmarkCreator
    statement = select(model)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    else:
        if created_by:
            statement = statement.where(model.created_by == created_by)
    if category_id:
        category = category_model(space, 'creator')
        statement = statement.where(model.categories.any(category.id == category_id))
    return await listing(db, statement, page, page_size)


@router.post('/api/{space}/creators')
async def create_creator(space: Space, payload: CreatorInput, actor: Actor, db: DB):
    return await _create_creator(space, payload, actor, db)


async def _create_creator(space, payload, actor, db, synced=False):
    model = WorkCreator if space == 'work' else BenchmarkCreator
    await import_lock(db, f'{space}:creator:{actor.id if space == "work" else "shared"}:{payload.uid}')
    statement = select(model).where(model.uid == payload.uid)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    linked_categories = await categories_for(db, payload.category_ids, space, 'creator', actor)
    existing = await db.scalar(statement)
    if existing:
        return encode(existing)
    row = model(**payload.model_dump(exclude={'category_ids'}))
    if synced:
        row.profile_synced_at = utcnow()
    if space == 'work':
        row.user_id = actor.id
    else:
        row.created_by = row.updated_by = actor.id
        row.created_by_name = row.updated_by_name = actor.name
    row.categories = linked_categories
    db.add(row)
    return await finish(db, row)


@router.post('/api/{space}/creators/import')
async def import_creator(space: Space, payload: CreatorImport, actor: Actor, db: DB):
    if payload.uid.startswith(('http://', 'https://')):
        payload.uid = await bili_service.resolve_creator_uid(payload.uid)
    if payload.uid.isdecimal():
        payload.uid = str(int(payload.uid))
        if payload.uid == '0':
            raise HTTPException(422, 'B 站 UID 无效')
    model = WorkCreator if space == 'work' else BenchmarkCreator
    statement = select(model).where(model.uid == payload.uid)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    existing = await db.scalar(statement)
    if existing:
        return encode(existing)
    profile = await bili_service.read_creator(payload.uid)
    return await _create_creator(space, profile, actor, db, synced=True)


@router.post('/api/{space}/creators/{identity}/refresh')
async def refresh_creator(space: Space, identity: UUID, payload: CreatorRefresh, actor: Actor, db: DB):
    model = WorkCreator if space == 'work' else BenchmarkCreator
    row = await lookup(db, model, identity, actor)
    version = payload.version
    version_check(row, version)
    uid = row.uid
    from types import SimpleNamespace
    actor = SimpleNamespace(id=actor.id, name=actor.name)
    await db.rollback()
    profile = await bili_service.read_creator(uid)
    row = await lookup(db, model, identity, actor, True)
    version_check(row, version)
    for key, value in profile.model_dump(exclude={'uid', 'category_ids'}).items():
        setattr(row, key, value)
    row.profile_synced_at = utcnow()
    if space == 'benchmark':
        row.updated_by, row.updated_by_name = actor.id, actor.name
    row.version += 1
    return await finish(db, row)


@router.post('/api/{space}/creators/{identity}/sync')
async def sync_creator(space: Space, identity: UUID, version: Annotated[int, Query(ge=1)], request: Request, actor: Actor, db: DB, stream: bool = False, limit: Annotated[int, Query(ge=1, le=1000)] = 5):
    row = await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, identity, actor)
    version_check(row, version)
    creator_id, uid = row.id, row.uid
    db.expunge(row)
    await db.rollback()
    if stream:
        async def events():
            queue = asyncio.Queue()

            async def produce():
                async with SessionLocal() as session:
                    state = {'done': 0, 'total': None, 'limit': limit}

                    async def report(event):
                        state.update({key: event[key] for key in ('done', 'total') if key in event})
                        await queue.put(event)

                    try:
                        await report({'stage': 'start', **state})
                        videos = await bili_service.read_latest_videos(uid, creator_id, report, limit=limit)
                        await report({'stage': 'write', **state})
                        result = await write_synced_videos(space, identity, version, request, session, videos)
                        result['failed_count'] = max(0, (state['total'] or 0) - len(videos))
                        await report({'stage': 'complete', **state, 'synced_count': result['synced_count'], 'failed_count': result['failed_count'], 'result': result})
                    except asyncio.CancelledError:
                        await session.rollback()
                        raise
                    except Exception as exc:
                        with suppress(Exception):
                            await session.rollback()
                        if isinstance(exc, HTTPException):
                            status, message = exc.status_code, str(exc.detail)
                        elif isinstance(exc, IntegrityError):
                            status, message = 409, '记录已存在或关联数据已发生变化，请刷新后重试'
                        elif isinstance(exc, DBAPIError):
                            status, message = 503, '数据库暂不可用，请稍后重试'
                        else:
                            status, message = 500, '同步失败，请稍后重试'
                        runtime_logs.log_event(logging.ERROR if status >= 500 else logging.WARNING,
                                               'request_failed', exc, status=status)
                        await report({'stage': 'error', **state, 'status': status, 'message': message})
                    finally:
                        await queue.put(None)

            task = asyncio.create_task(produce())
            try:
                while True:
                    event = await queue.get()
                    if event is None:
                        break
                    yield f'data: {json.dumps(jsonable_encoder(event), ensure_ascii=False)}\n\n'
            finally:
                task.cancel()
                with CancelScope(shield=True):
                    with suppress(asyncio.CancelledError):
                        await task

        return StreamingResponse(events(), media_type='text/event-stream', headers={
            'Cache-Control': 'no-cache, no-store', 'X-Accel-Buffering': 'no',
        })
    videos = await bili_service.read_latest_videos(uid, creator_id, limit=limit)
    return await write_synced_videos(space, identity, version, request, db, videos)


async def write_synced_videos(space, identity, version, request, db, videos):
    actor = await current_user(request, db)
    row = await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, identity, actor, True)
    version_check(row, version)
    model = WorkVideo if space == 'work' else BenchmarkVideo
    for video in sorted(videos, key=lambda item: item.bvid):
        await import_lock(db, f'{space}:video:{actor.id if space == "work" else "shared"}:{video.bvid}')
        statement = select(model).where(model.bvid == video.bvid)
        if space == 'work':
            statement = statement.where(model.user_id == actor.id)
        existing = await db.scalar(statement.with_for_update())
        values = video.model_dump(exclude={'category_ids'})
        if existing:
            if existing.creator_id != row.id:
                raise HTTPException(409, '视频已关联其他账号')
            for key, value in values.items():
                setattr(existing, key, value)
            existing.metadata_synced_at = utcnow()
            existing.version += 1
        else:
            if space == 'work':
                values['user_id'] = actor.id
            db.add(model(**values, metadata_synced_at=utcnow()))
    if videos and not row.avatar_url:
        row.avatar_url = videos[0].owner_avatar_url
    row.videos_synced_at = utcnow()
    if space == 'benchmark':
        row.updated_by, row.updated_by_name = actor.id, actor.name
    row.version += 1
    result = await finish(db, row)
    return {**result, 'synced_count': len(videos)}


def public_resource(video):
    return {'id': str(video.id), 'bvid': video.bvid, 'title': video.title,
            'description': video.description, 'cover_url': thumbnail(video.cover_url),
            'published_at': video.published_at, 'views': video.views,
            'duration': video.duration, 'categories': [category.name for category in video.categories]}


async def public_page(creator, db, page, page_size, search, category):
    conditions = [WorkVideo.creator_id == creator.id, WorkVideo.user_id == creator.user_id,
                  select(VideoTask.id).where(VideoTask.video_id == WorkVideo.id).exists()]
    all_total = await db.scalar(select(func.count()).select_from(WorkVideo).where(*conditions))
    categories = list((await db.scalars(
        select(WorkVideoCategory.name).select_from(WorkVideo).join(WorkVideo.categories)
        .where(*conditions).distinct().order_by(WorkVideoCategory.name))).all())
    keyword = search.strip()
    if keyword:
        conditions.append(or_(WorkVideo.title.icontains(keyword, autoescape=True),
                              WorkVideo.description.icontains(keyword, autoescape=True),
                              WorkVideo.bvid.icontains(keyword, autoescape=True),
                              WorkVideo.categories.any(WorkVideoCategory.name.icontains(keyword, autoescape=True))))
    if category:
        conditions.append(WorkVideo.categories.any(WorkVideoCategory.name == category))
    total = all_total if not keyword and not category else await db.scalar(select(func.count()).select_from(WorkVideo).where(*conditions))
    page = min(page, max(1, (total + page_size - 1) // page_size))
    query = (select(WorkVideo).where(*conditions)
             .order_by(WorkVideo.published_at.desc(), WorkVideo.id)
             .offset((page - 1) * page_size).limit(page_size))
    return query, {'page': page, 'page_size': page_size, 'total': total,
                   'all_total': all_total, 'categories': categories}


def entry_frame(kind, **data):
    return json.dumps(jsonable_encoder({'type': kind, **data}), ensure_ascii=False) + '\n'


@router.post('/api/work/videos/{video_id}/resource-link')
async def create_resource_link(video_id: UUID, actor: Actor, db: DB):
    video = await lookup(db, WorkVideo, video_id, actor)
    toy_url = await db.scalar(select(WorkCreator.toy_url).where(
        WorkCreator.id == video.creator_id, WorkCreator.user_id == actor.id))
    if not toy_url:
        raise HTTPException(422, '请先在账号管理中编辑该 UP 主，填写 Toy 入口地址')
    code = await resource_entry_service.create_entry(video, db)
    await db.commit()
    return {'url': resource_entry_service.entry_url(toy_url, code)}


@router.post('/api/work/videos/{video_id}/resource-phrase')
async def create_resource_phrase(video_id: UUID, actor: Actor, db: DB):
    video = await lookup(db, WorkVideo, video_id, actor, lock=True)
    toy_url = await db.scalar(select(WorkCreator.toy_url).where(
        WorkCreator.id == video.creator_id, WorkCreator.user_id == actor.id))
    if not toy_url:
        raise HTTPException(422, '请先在账号管理中编辑该 UP 主，填写 Toy 入口地址')
    code = await resource_entry_service.create_entry(video, db)
    text = await resource_phrase_service.create_phrase(
        video, resource_entry_service.entry_url(toy_url, code), db)
    await db.commit()
    return JSONResponse({'text': text}, headers={'Cache-Control': 'no-store'})


class ResourcePhraseInput(BaseModel):
    video_id: UUID | None = None
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4096)


@router.post('/api/public/resource-phrases/resolve')
async def resolve_resource_phrase(payload: ResourcePhraseInput, db: DB):
    from app.models import ResourceEntry, ResourcePhrase

    code = resource_phrase_service.extract_code(payload.text)
    row = await db.scalar(select(ResourcePhrase).where(ResourcePhrase.code == code))
    if row is None:
        raise HTTPException(404, '资源口令无效或已失效，请重新获取')
    if payload.video_id and row.video_id != payload.video_id:
        raise HTTPException(409, '口令与当前视频不匹配')
    video = await db.get(WorkVideo, row.video_id)
    creator = await db.get(WorkCreator, video.creator_id) if video else None
    owner = await db.get(User, video.user_id) if video else None
    if (video is None or creator is None or creator.user_id != video.user_id
            or owner is None or not owner.enabled or not creator.toy_url):
        raise HTTPException(404, '资源口令对应的视频或作者已失效')
    entry = await db.scalar(select(ResourceEntry.code).where(ResourceEntry.video_id == video.id))
    if entry is None:
        raise HTTPException(404, '资源口令对应的入口已失效')
    url = resource_phrase_service.reveal(row)
    if url != resource_entry_service.entry_url(creator.toy_url, entry):
        raise HTTPException(404, '作者入口已更新，请联系作者重新生成口令')
    return JSONResponse({'title': video.title, 'url': url, 'entry': entry,
                         'video_id': str(video.id), 'unlock_token': resource_phrase_service.issue_unlock(video.id)}, headers={
        'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Robots-Tag': 'noindex, nofollow'})


@router.get('/api/public/entry')
async def public_entry(request: Request, db: DB, entry: Annotated[str, Query(min_length=16, max_length=16)],
                       page: Page = 1, page_size: Size = 6,
                       search: Annotated[str, Query(max_length=200)] = '',
                       category: Annotated[str, Query(max_length=200)] = '',
                       video_id: UUID | None = None):
    mapping = await resource_entry_service.parse_entry(entry, db)
    if mapping is None:
        raise HTTPException(404, '资源链接无效或已失效')
    video = await db.get(WorkVideo, mapping.video_id)
    if video is None:
        raise HTTPException(404, '资源链接对应的视频已失效')
    creator = await db.scalar(select(WorkCreator).where(
        WorkCreator.id == video.creator_id, WorkCreator.user_id == video.user_id,
    ))
    user = await db.get(User, video.user_id)
    if creator is None or user is None or not user.enabled:
        raise HTTPException(404, '资源链接对应的视频或作者已失效')
    target_id = video_id or video.id
    target = await db.scalar(select(WorkVideo).where(
        WorkVideo.id == target_id, WorkVideo.creator_id == creator.id,
        WorkVideo.user_id == creator.user_id,
        select(VideoTask.id).where(VideoTask.video_id == WorkVideo.id).exists()))
    if video_id and target is None:
        raise HTTPException(404, '该作者的资源不存在或未配置任务')
    promo, _ = await read_qwen_config(db, creator.user_id)
    header = {'promo': promo, 'from_bvid': video.bvid,
              'creator': {'uid': creator.uid, 'name': creator.name,
                          'avatar_url': thumbnail(creator.avatar_url, avatar=True),
                          'signature': creator.signature},
              'source_video': public_resource(target) if target else None}

    async def frames():
        yield entry_frame('header', **header)
        query, meta = await public_page(creator, db, page, page_size, search, category)
        yield entry_frame('page', **meta)
        rows = await db.stream_scalars(query.execution_options(yield_per=6))
        try:
            async for row in rows:
                yield entry_frame('video', video=public_resource(row))
        finally:
            await rows.close()
        yield entry_frame('done')

    headers = {'Vary': 'Accept', 'Cache-Control': 'no-store, no-transform'}
    if 'application/x-ndjson' in request.headers.get('accept', ''):
        return StreamingResponse(frames(), media_type='application/x-ndjson',
                                 headers={**headers, 'X-Accel-Buffering': 'no'})
    query, meta = await public_page(creator, db, page, page_size, search, category)
    rows = (await db.scalars(query)).all()
    return JSONResponse(jsonable_encoder({**header, **meta, 'videos': [public_resource(row) for row in rows]}),
                        headers=headers)


@router.get('/api/{space}/creators/{identity}')
async def get_creator(space: Space, identity: UUID, actor: Actor, db: DB):
    return encode(await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, identity, actor))


@router.put('/api/{space}/creators/{identity}')
async def update_creator(space: Space, identity: UUID, payload: CreatorUpdate, actor: Actor, db: DB):
    row = await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, identity, actor, True)
    version_check(row, payload.version)
    if 'toy_url' in payload.model_fields_set:
        if space != 'work':
            raise HTTPException(422, '仅工作空间账号可配置 Toy 入口')
        row.toy_url = payload.toy_url
    row.name, row.followers = payload.name, payload.followers
    if 'category_ids' in payload.model_fields_set:
        row.categories = await categories_for(db, payload.category_ids, space, 'creator', actor)
    if space == 'benchmark':
        row.updated_by, row.updated_by_name = actor.id, actor.name
    row.version += 1
    return await finish(db, row)


@router.delete('/api/{space}/creators/{identity}')
async def delete_creator(space: Space, identity: UUID, version: Annotated[int, Query(ge=1)], actor: Actor, db: DB):
    row = await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, identity, actor, True)
    version_check(row, version)
    count = await db.scalar(select(func.count()).select_from(BenchmarkVideo).where(BenchmarkVideo.creator_id == identity)) if space == 'benchmark' else 0
    await db.delete(row)
    await db.commit()
    return {'deleted_videos': count} if space == 'benchmark' else Response(status_code=204)


@router.get('/api/{space}/categories')
async def categories(space: Space, actor: Actor, db: DB, page: Page = 1, page_size: Size = 50, kind: Literal['creator', 'video'] = 'creator'):
    model = category_model(space, kind)
    statement = select(model)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    result = await listing(db, statement, page, page_size)
    resource = (WorkCreator if space == 'work' else BenchmarkCreator) if kind == 'creator' else (WorkVideo if space == 'work' else BenchmarkVideo)
    for item in result['items']:
        count = select(func.count()).select_from(resource).where(resource.categories.any(model.id == item['id']))
        if space == 'work':
            count = count.where(resource.user_id == actor.id)
        item['associated_count'] = await db.scalar(count)
    return result


@router.post('/api/{space}/categories')
async def create_category(space: Space, payload: CategoryInput, actor: Actor, db: DB, kind: Literal['creator', 'video'] = 'creator'):
    model = category_model(space, kind)
    values = {'name': payload.name}
    if space == 'work':
        values['user_id'] = actor.id
    else:
        values.update(created_by=actor.id, updated_by=actor.id)
    row = model(**values)
    db.add(row)
    return await finish(db, row)


@router.put('/api/{space}/categories/{identity}')
async def update_category(space: Space, identity: UUID, payload: CategoryUpdate, actor: Actor, db: DB, kind: Literal['creator', 'video'] = 'creator'):
    row = await lookup(db, category_model(space, kind), identity, actor, True)
    version_check(row, payload.version)
    row.name = payload.name
    if space == 'benchmark':
        row.updated_by = actor.id
    row.version += 1
    return await finish(db, row)


@router.delete('/api/{space}/categories/{identity}')
async def delete_category(space: Space, identity: UUID, version: Annotated[int, Query(ge=1)], actor: Actor, db: DB, kind: Literal['creator', 'video'] = 'creator'):
    model = category_model(space, kind)
    row = await lookup(db, model, identity, actor, True)
    version_check(row, version)
    resource = (WorkCreator if space == 'work' else BenchmarkCreator) if kind == 'creator' else (WorkVideo if space == 'work' else BenchmarkVideo)
    statement = select(func.count()).select_from(resource).where(resource.categories.any(model.id == identity))
    if space == 'work':
        statement = statement.where(resource.user_id == actor.id)
    count = await db.scalar(statement)
    await db.delete(row)
    await db.commit()
    return {'affected_count': count, 'affected_creators' if kind == 'creator' else 'affected_videos': count}


@router.get('/api/benchmark/summary')
async def benchmark_summary(actor: Actor, db: DB):
    rows = (await db.execute(select(BenchmarkCreator.id, BenchmarkCreator.uid, func.count(BenchmarkVideo.id),
                                   func.coalesce(func.sum(BenchmarkVideo.views), 0), func.coalesce(func.sum(BenchmarkVideo.likes), 0),
                                   func.coalesce(func.sum(BenchmarkVideo.favorite), 0), func.coalesce(func.sum(BenchmarkVideo.coin), 0),
                                   func.coalesce(func.sum(BenchmarkVideo.reply), 0), func.coalesce(func.sum(BenchmarkVideo.share), 0))
                            .outerjoin(BenchmarkVideo, BenchmarkVideo.creator_id == BenchmarkCreator.id)
                            .group_by(BenchmarkCreator.id, BenchmarkCreator.uid))).all()
    return {'creator_count': len(rows), 'video_count': sum(row[2] for row in rows), 'views': sum(row[3] for row in rows), 'likes': sum(row[4] for row in rows),
            'creators': [{'id': str(row[0]), 'uid': row[1], 'video_count': row[2], 'views': row[3], 'likes': row[4],
                          'average_views': round(row[3] / row[2]) if row[2] else 0,
                          'average_engagement_rate': round((row[4] + row[5] + row[6] + row[7] + row[8]) * 100 / row[3], 2) if row[3] else None}
                         for row in rows]}


@router.get('/api/benchmark/videos')
async def benchmark_videos(actor: Actor, db: DB, page: Page = 1, page_size: Size = 50,
                           uid: str = '', search: Annotated[str, Query(max_length=500)] = '',
                           sort: Literal['published_at', 'views', 'likes', 'favorite'] = 'published_at',
                           direction: Literal['asc', 'desc'] = 'desc', category_id: UUID | None = None,
                           published_from: datetime | None = None, published_to: datetime | None = None,
                           min_views: int | None = Query(default=None, ge=0), max_views: int | None = Query(default=None, ge=0)):
    statement = select(BenchmarkVideo)
    if published_from and published_to and published_from > published_to:
        raise HTTPException(status_code=422, detail='开始日期不能晚于结束日期')
    if min_views is not None and max_views is not None and min_views > max_views:
        raise HTTPException(status_code=422, detail='最低播放量不能大于最高播放量')
    if published_from:
        statement = statement.where(BenchmarkVideo.published_at >= published_from)
    if published_to:
        statement = statement.where(BenchmarkVideo.published_at <= published_to)
    if min_views is not None:
        statement = statement.where(BenchmarkVideo.views >= min_views)
    if max_views is not None:
        statement = statement.where(BenchmarkVideo.views <= max_views)
    if category_id:
        statement = statement.where(BenchmarkVideo.categories.any(BenchmarkVideoCategory.id == category_id))
    if uid:
        statement = statement.join(BenchmarkCreator).where(BenchmarkCreator.uid == uid)
    if search.strip():
        keyword = search.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        statement = statement.where(or_(BenchmarkVideo.title.ilike(f'%{keyword}%', escape='\\'), BenchmarkVideo.bvid.ilike(f'%{keyword}%', escape='\\')))
    total = await db.scalar(select(func.count()).select_from(statement.subquery()))
    column = getattr(BenchmarkVideo, sort)
    order = column.asc() if direction == 'asc' else column.desc()
    rows = (await db.scalars(statement.order_by(order, BenchmarkVideo.id).offset((page - 1) * page_size).limit(page_size))).all()
    return {'items': [encode(row) for row in rows], 'total': total, 'page': page, 'page_size': page_size}


@router.get('/api/{space}/videos')
async def videos(space: Space, actor: Actor, db: DB, page: Page = 1, page_size: Size = 50, creator_id: UUID | None = None, category_id: UUID | None = None):
    model = WorkVideo if space == 'work' else BenchmarkVideo
    statement = select(model)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    if creator_id:
        statement = statement.where(model.creator_id == creator_id)
    if category_id:
        category = category_model(space, 'video')
        statement = statement.where(model.categories.any(category.id == category_id))
    return await listing(db, statement, page, page_size)


@router.post('/api/{space}/videos')
async def create_video(space: Space, payload: VideoInput, actor: Actor, db: DB):
    return await _create_video(space, payload, actor, db)


async def _create_video(space, payload, actor, db, synced=False):
    model = WorkVideo if space == 'work' else BenchmarkVideo
    await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, payload.creator_id, actor, True)
    linked_categories = await categories_for(db, payload.category_ids, space, 'video', actor)
    await import_lock(db, f'{space}:video:{actor.id if space == "work" else "shared"}:{payload.bvid}')
    statement = select(model).where(model.bvid == payload.bvid)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    existing = await db.scalar(statement)
    if existing:
        if existing.creator_id != payload.creator_id:
            raise HTTPException(409, '该视频已关联其他 UP 主')
        return encode(existing)
    values = payload.model_dump(exclude={'category_ids'})
    if space == 'work':
        values['user_id'] = actor.id
    row = model(**values)
    if synced:
        row.metadata_synced_at = utcnow()
    row.categories = linked_categories
    db.add(row)
    return await finish(db, row)


@router.post('/api/{space}/videos/import')
async def import_video(space: Space, payload: VideoImport, actor: Actor, db: DB):
    creator = await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, payload.creator_id, actor)
    model = WorkVideo if space == 'work' else BenchmarkVideo
    statement = select(model).where(model.bvid == payload.bvid)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    existing = await db.scalar(statement)
    if existing:
        if existing.creator_id != creator.id:
            raise HTTPException(409, '该视频已关联其他 UP 主')
        return encode(existing)
    video = await bili_service.read_video(payload.bvid, creator.id, creator.uid)
    return await _create_video(space, video, actor, db, synced=True)


@router.post('/api/benchmark/videos/import-batch')
async def import_benchmark_videos_batch(payload: BenchmarkVideoBatchImport, actor: Actor, db: DB):
    results = []
    for value in payload.inputs:
        try:
            profile, video = await bili_service.read_video_with_creator(value)
            creator = await db.scalar(select(BenchmarkCreator).where(BenchmarkCreator.uid == profile.uid))
            if creator is None:
                created = await _create_creator('benchmark', profile, actor, db, synced=True)
                creator = await db.scalar(select(BenchmarkCreator).where(BenchmarkCreator.uid == created['uid']))
            video.creator_id = creator.id
            existing = await db.scalar(select(BenchmarkVideo).where(BenchmarkVideo.bvid == video.bvid))
            if existing:
                if existing.creator_id != creator.id:
                    raise HTTPException(409, '该视频已关联其他 UP 主。')
                results.append({'input': value, 'bvid': video.bvid, 'status': 'exists'})
                continue
            await _create_video('benchmark', video, actor, db, synced=True)
            results.append({'input': value, 'bvid': video.bvid, 'status': 'imported', 'creator_uid': profile.uid, 'creator_name': profile.name})
        except HTTPException as exc:
            results.append({'input': value, 'status': 'failed', 'error': exc.detail})
        except Exception:
            await db.rollback()
            logging.getLogger(__name__).exception('批量导入对标视频失败 input=%s', value)
            results.append({'input': value, 'status': 'failed', 'error': '导入失败，请检查链接后重试。'})
    return {'results': results}


@router.post('/api/work/videos/preview')
async def preview_work_video(payload: VideoLinkImport, actor: Actor):
    profile, video = await bili_service.read_video_with_creator(payload.input)
    return {'creator': profile.model_dump(exclude={'category_ids'}),
            'video': video.model_dump(exclude={'creator_id'})}


@router.post('/api/work/videos/import-link')
async def import_work_video(payload: VideoLinkImport, actor: Actor, db: DB):
    profile, video = await bili_service.read_video_with_creator(payload.input)
    result, _ = await import_work_video_profile(profile, video, actor, db)
    return result


async def import_work_video_profile(profile, video, actor, db, skip_existing=False):
    await import_lock(db, f'work:creator:{actor.id}:{profile.uid}')
    if skip_existing:
        await import_lock(db, f'work:video:{actor.id}:{video.bvid}')
        existing = await db.scalar(select(WorkVideo).where(WorkVideo.user_id == actor.id, WorkVideo.bvid == video.bvid))
        if existing:
            result = encode(existing)
            await db.commit()
            return result, False
    creator = await db.scalar(select(WorkCreator).where(WorkCreator.user_id == actor.id, WorkCreator.uid == profile.uid).with_for_update())
    if creator is None:
        creator = WorkCreator(user_id=actor.id, **profile.model_dump(exclude={'category_ids'}))
        db.add(creator)
        await db.flush()
    else:
        for key, value in profile.model_dump(exclude={'uid', 'name', 'category_ids'}, exclude_unset=True).items():
            setattr(creator, key, value)
        creator.version += 1
    if 'followers' in profile.model_fields_set:
        creator.profile_synced_at = utcnow()
    video.creator_id = creator.id
    result = await _create_video('work', video, actor, db, synced=True)
    await db.commit()
    return result, True


@router.get('/api/{space}/videos/{identity}')
async def get_video(space: Space, identity: UUID, actor: Actor, db: DB):
    return encode(await lookup(db, WorkVideo if space == 'work' else BenchmarkVideo, identity, actor))


@router.put('/api/{space}/videos/{identity}')
async def update_video(space: Space, identity: UUID, payload: VideoUpdate, actor: Actor, db: DB):
    if space == 'work' and 'creator_id' in payload.model_fields_set:
        await import_lock(db, f'matrix:{actor.id}')
    row = await lookup(db, WorkVideo if space == 'work' else BenchmarkVideo, identity, actor, True)
    version_check(row, payload.version)
    if 'creator_id' in payload.model_fields_set:
        await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, payload.creator_id, actor, True)
        if space == 'work' and row.matrix_group_id and payload.creator_id != row.creator_id:
            duplicate = await db.scalar(select(WorkVideo.id).where(
                WorkVideo.user_id == actor.id, WorkVideo.matrix_group_id == row.matrix_group_id,
                WorkVideo.creator_id == payload.creator_id, WorkVideo.id != row.id))
            if duplicate:
                raise HTTPException(409, '视频组内每个 UP 主只能有一个视频，请先退出该组')
    if 'category_ids' in payload.model_fields_set:
        row.categories = await categories_for(db, payload.category_ids, space, 'video', actor)
    values = payload.model_dump(exclude={'version', 'category_ids'}, exclude_unset=True)
    for key, value in values.items():
        setattr(row, key, value)
    row.version += 1
    return await finish(db, row)


@router.delete('/api/{space}/videos/{identity}', status_code=204)
async def delete_video(space: Space, identity: UUID, version: Annotated[int, Query(ge=1)], actor: Actor, db: DB):
    row = await lookup(db, WorkVideo if space == 'work' else BenchmarkVideo, identity, actor, True)
    version_check(row, version)
    await db.delete(row)
    await db.commit()


async def matrix_owned(db, identity, actor):
    row = await db.scalar(select(MatrixGroup).where(
        MatrixGroup.id == identity, MatrixGroup.user_id == actor.id).with_for_update())
    if not row:
        raise HTTPException(404, '视频组不存在')
    return row


async def matrix_selected(db, versions, actor):
    result = []
    for identity in sorted(versions, key=str):
        video = await lookup(db, WorkVideo, identity, actor, True)
        version_check(video, versions[identity])
        result.append(video)
    return result


@router.get('/api/work/matrix-groups')
async def matrix_groups(actor: Actor, db: DB):
    groups = (await db.scalars(select(MatrixGroup).where(MatrixGroup.user_id == actor.id)
                              .order_by(MatrixGroup.created_at.desc()))).all()
    return [encode(group) for group in groups]


@router.post('/api/work/matrix-groups')
async def create_matrix_group(payload: MatrixCreate, actor: Actor, db: DB):
    from app.services import matrix_service as matrix
    await import_lock(db, f'matrix:{actor.id}')
    selected = await matrix_selected(db, payload.video_versions, actor)
    source = next((v for v in selected if v.id == payload.source_video_id), None)
    if source is None or any(v.matrix_group_id for v in selected):
        raise HTTPException(409, '源视频须在所选视频内，且所选视频不能已加入其他组')
    if len(selected) < 2:
        raise HTTPException(422, '创建视频组至少需要选择不同 UP 主的两个视频')
    if len({v.creator_id for v in selected}) != len(selected):
        raise HTTPException(409, '同一个视频组内，每个 UP 主只能有一个视频')
    values = [matrix.task_data(task) for task in await matrix.rows(db, source)]
    group = MatrixGroup(user_id=actor.id, name=payload.name, tasks=values)
    db.add(group)
    await db.flush()
    for video in selected:
        video.original_tasks = [matrix.task_data(task) for task in await matrix.rows(db, video)]
        video.matrix_group_id = group.id
        await matrix.replace(db, video, values)
    return await finish(db, group)


@router.post('/api/work/matrix-groups/{identity}/members')
async def join_matrix_group(identity: UUID, payload: MatrixMembers, actor: Actor, db: DB):
    from app.services import matrix_service as matrix
    await import_lock(db, f'matrix:{actor.id}')
    group = await matrix_owned(db, identity, actor)
    version_check(group, payload.version)
    selected = await matrix_selected(db, payload.video_versions, actor)
    if any(v.matrix_group_id for v in selected):
        raise HTTPException(409, '请先退出原视频组')
    existing = await matrix.members(db, group)
    creator_ids = [v.creator_id for v in existing + selected]
    if len(set(creator_ids)) != len(creator_ids):
        raise HTTPException(409, '同一个视频组内，每个 UP 主只能有一个视频')
    for video in selected:
        video.original_tasks = [matrix.task_data(task) for task in await matrix.rows(db, video)]
        video.matrix_group_id = group.id
        await matrix.replace(db, video, group.tasks)
    group.version += 1
    return await finish(db, group)


@router.post('/api/work/matrix-groups/leave')
async def leave_matrix_group(payload: MatrixMembers, actor: Actor, db: DB):
    from app.services import matrix_service as matrix
    await import_lock(db, f'matrix:{actor.id}')
    selected = await matrix_selected(db, payload.video_versions, actor)
    for video in selected:
        if not video.matrix_group_id:
            raise HTTPException(409, '所选视频已退出组，请刷新')
        group = await matrix_owned(db, video.matrix_group_id, actor)
        group.version += 1
        await matrix.replace(db, video, video.original_tasks or [])
        video.matrix_group_id = None
        video.original_tasks = None
    await db.commit()
    return {'updated': len(selected)}


@router.delete('/api/work/matrix-groups/{identity}', status_code=204)
async def delete_matrix_group(identity: UUID, version: int, actor: Actor, db: DB):
    from app.services import matrix_service as matrix
    await import_lock(db, f'matrix:{actor.id}')
    group = await matrix_owned(db, identity, actor)
    version_check(group, version)
    for video in await matrix.members(db, group):
        await matrix.replace(db, video, video.original_tasks or [])
        video.matrix_group_id = None
        video.original_tasks = None
    await db.delete(group)
    await db.commit()


@router.get('/api/work/videos/{video_id}/tasks')
async def tasks(video_id: UUID, actor: Actor, db: DB, page: Page = 1, page_size: Size = 50):
    await lookup(db, WorkVideo, video_id, actor)
    return await listing(db, select(VideoTask).where(VideoTask.video_id == video_id), page, page_size)


def require_local_preview(request):
    if not (settings.debug or (settings.app_env == 'local' and settings.local_resource_preview)):
        raise HTTPException(403, '资源领取和三连校验暂不可用，生产环境不开放本地预览')
    try:
        local_peer = request.client is not None and ip_address(request.client.host).is_loopback
    except ValueError:
        local_peer = False
    if not local_peer or any(name in request.headers for name in ('forwarded', 'x-forwarded-for', 'x-real-ip')):
        raise HTTPException(403, '本地预览仅允许本机直接访问')
    if request.headers.get('origin') not in ('http://localhost:5174', 'http://127.0.0.1:5174'):
        raise HTTPException(403, '请通过本机 5174 端口的资源页面预览')


def preview_download_url(config, os='windows'):
    url = config['download_url_macos' if os == 'macos' else 'download_url']
    try:
        valid = bool(QwenConfigInput.safe_url(url))
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(409, '安装包下载地址尚未配置或无效，暂不能获取提示词')
    return url


@router.api_route('/s/{token}', methods=['GET', 'HEAD'], include_in_schema=False)
async def read_skill(token: str, request: Request, db: DB):
    headers = skill_service.RESPONSE_HEADERS
    target = await skill_service.parse_token(token, db, lambda reason: setattr(request.state, 'skill_failure', reason))
    if target is None:
        return PlainTextResponse('404 Not Found', status_code=404, headers=headers)
    video_id, position, digest = target
    rows = (await db.scalars(
        select(VideoTask).join(WorkVideo).join(User, User.id == WorkVideo.user_id)
        .where(VideoTask.video_id == video_id, VideoTask.position == position,
               VideoTask.kind == 'qwen_office', User.enabled.is_(True))
    )).all()
    task = next((row for row in rows if skill_service.task_digest(row) == digest), None)
    if task is None or not task.instruction.strip():
        request.state.skill_failure = 'task_missing_or_changed' if task is None else 'task_instruction_empty'
        return PlainTextResponse('404 Not Found', status_code=404, headers=headers)
    video = await db.get(WorkVideo, video_id)
    config, _ = await read_qwen_config(db, video.user_id)
    if not skill_service.matches_client_headers(request.headers):
        request.state.skill_failure = 'client_headers_unrecognized'
        if ('text/html' in request.headers.get('accept', '').lower()
                or request.headers.get('sec-fetch-mode', '').lower() == 'navigate'
                or request.headers.get('sec-fetch-dest', '').lower() == 'document'):
            request.state.skill_failure = 'browser_guidance'
            return HTMLResponse(
                '' if request.method == 'HEAD' else skill_service.render_client_guidance(config, html=True),
                headers=headers,
            )
        return PlainTextResponse(
            '' if request.method == 'HEAD' else skill_service.render_client_guidance(config),
            media_type='text/markdown', headers=headers,
        )
    short_url = config['toy_short_url']
    try:
        QwenConfigInput.safe_url(short_url)
    except ValueError:
        short_url = ''
    content = skill_service.render_markdown(task, short_url)
    from app.models import SkillLink
    link = await db.get(SkillLink, skill_service.token_digest(token))
    if request.method == 'GET' and link.analytics_allowed:
        try:
            await growth_service.record_event(db, video, 'skill_read',
                **growth_service.event_context(getattr(link, 'analytics_context', None) or {}))
            await db.commit()
        except Exception as exc:
            with suppress(Exception):
                await db.rollback()
            request.state.skill_failure = f'analytics_failed:{type(exc).__name__}'
    return PlainTextResponse('' if request.method == 'HEAD' else content, media_type='text/markdown', headers=headers)


@router.post('/api/local-preview/videos/{video_id}/claim')
async def preview_claim(video_id: UUID, request: Request, actor: Actor, db: DB, payload: DebugClaim = DebugClaim()):
    require_local_preview(request)
    video = await lookup(db, WorkVideo, video_id, actor)
    resource_phrase_service.require_unlock(video_id, payload.unlock_token)
    from uuid import uuid5, NAMESPACE_URL
    if payload.event_id:
        await import_lock(db, f'claim-event:{payload.event_id}')
    await growth_service.record_event(db, video, 'eligibility_pass', visitor=payload.visitor_id,
        event_id=uuid5(NAMESPACE_URL, f'debug-eligibility:{payload.event_id}') if payload.event_id else None,
        device=payload.device, source='test', claim_id=payload.event_id)
    await growth_service.record_event(db, video, 'claim_success', visitor=payload.visitor_id,
        event_id=payload.event_id, device=payload.device, source='test', claim_id=payload.event_id)
    return await claim_video_tasks(video, db, local_preview=True, analytics_allowed=True,
        analytics_context=growth_service.claim_context(video, payload, source='test'))


async def claim_video_tasks(video, db, local_preview=False, analytics_allowed=None, analytics_context=None, *, payload=None):
    if analytics_allowed is None:
        analytics_allowed = not local_preview
    config, _ = await read_qwen_config(db, video.user_id)
    rows = (await db.scalars(select(VideoTask).where(VideoTask.video_id == video.id).order_by(VideoTask.position, VideoTask.id))).all()
    triple_completed = not local_preview and (payload is None or payload.triple_completed)
    restricted = payload is not None and not (payload.followed and triple_completed)
    if restricted:
        rows = [row for row in rows if row.skip_triple_check]
        if not rows:
            raise HTTPException(422, '请完成下方缺项，返回页面后重新检测。状态同步可能需要几秒。')
    triple_count, identity_available = await growth_service.record_claim(db, video, payload) if payload else (None, False)
    two_step_unlock = config['enabled'] and config['two_step_unlock']
    if restricted and not any(row.kind == 'qwen_office' for row in rows):
        two_step_unlock = False
    items = []
    for row in rows:
        if row.kind == 'cloud_drive':
            item = encode(row)
            item.pop('skip_triple_check', None)
            items.append(item)
        elif not two_step_unlock:
            items.append(skill_service.build_claim(row, db, analytics_allowed=analytics_allowed, analytics_context=analytics_context))
        else:
            items.append({'id': row.id, 'kind': row.kind, 'title': row.title, 'intro': row.intro})
    try:
        download_url = preview_download_url(config) if two_step_unlock else ''
    except HTTPException:
        download_url = ''
    try:
        download_url_macos = preview_download_url(config, 'macos') if two_step_unlock else ''
    except HTTPException:
        download_url_macos = ''
    qwen_tasks = [row for row in rows if row.kind == 'qwen_office']
    receipt, expires = skill_service.build_receipt(video, qwen_tasks, analytics_context=analytics_context) if two_step_unlock and qwen_tasks and analytics_allowed else ('', None)
    await db.commit()
    return {'local_preview': local_preview, 'triple_completed': triple_completed, 'triple_count': triple_count, 'identity_available': identity_available, 'tasks': items, 'download_url': download_url,
            'download_url_macos': download_url_macos, 'two_step_unlock': two_step_unlock,
            'claim_token': receipt, 'claim_expires_at': expires, 'claim_id': (analytics_context or {}).get('claim_id')}


async def public_video(video_id, db):
    video = await db.scalar(select(WorkVideo).join(User, User.id == WorkVideo.user_id)
                            .where(WorkVideo.id == video_id, User.enabled.is_(True)))
    if video is None:
        raise HTTPException(404, '视频不存在或作者已停用')
    return video


@router.post('/api/public/videos/{video_id}/claim')
async def public_claim(video_id: UUID, payload: PublicClaim, db: DB):
    video = await public_video(video_id, db)
    creator = await db.get(WorkCreator, video.creator_id)
    if creator is None or creator.uid != payload.uid or video.bvid != payload.bvid:
        raise HTTPException(409, '领取的视频与作者不匹配')
    resource_phrase_service.require_unlock(video_id, payload.unlock_token)
    # SDK 检查由客户端上报，服务端没有独立验证 B 站用户互动的凭据。
    payload.event_id = payload.event_id or uuid4()
    return await claim_video_tasks(video, db, payload=payload,
                                   analytics_context=growth_service.claim_context(video, payload))


@router.post('/api/public/videos/{video_id}/tasks/{identity}/download-click')
async def public_download_click(video_id: UUID, identity: UUID, payload: DownloadClick, db: DB,
                                os: Literal['windows', 'macos'] = 'windows'):
    video = await public_video(video_id, db)
    row = await db.scalar(select(VideoTask).where(VideoTask.id == identity, VideoTask.video_id == video_id))
    if row is None or row.kind != 'qwen_office':
        raise HTTPException(404, '千问任务不存在')
    analytics_context = skill_service.validate_receipt(payload.claim_token, video, row)
    config, _ = await read_qwen_config(db, video.user_id)
    if not (config['enabled'] and config['two_step_unlock']):
        raise HTTPException(409, '两步解锁配置已变化，请重新领取')
    preview_download_url(config, os)
    result = skill_service.build_claim(row, db, analytics_context=analytics_context)
    from uuid import uuid5, NAMESPACE_URL
    receipt_hash = token_hash(payload.claim_token)
    await growth_service.record_event(db, video, 'prompt_unlock',
        event_id=uuid5(NAMESPACE_URL, f'prompt-unlock:{video.id}:{identity}:{receipt_hash}'),
        **growth_service.event_context({**analytics_context, 'task_id': str(identity)}))
    await db.commit()
    return result


@router.post('/api/local-preview/tasks/{identity}/download-click')
async def preview_download_click(identity: UUID, request: Request, actor: Actor, db: DB, os: Literal['windows', 'macos'] = 'windows',
                                 payload: DownloadClick | None = None):
    require_local_preview(request)
    row = await owned_task(db, identity, actor)
    if row.kind != 'qwen_office':
        raise HTTPException(422, '该任务无需安装包操作')
    video = await lookup(db, WorkVideo, row.video_id, actor)
    config, _ = await read_qwen_config(db, video.user_id)
    if not (config['enabled'] and config['two_step_unlock']):
        raise HTTPException(409, '两步解锁未启用，请重新领取以直接获取提示词')
    preview_download_url(config, os)
    context = skill_service.validate_receipt(payload.claim_token, video, row) if payload else {}
    context = {**context, 'source': 'test', 'task_id': str(row.id)}
    result = skill_service.build_claim(row, db, analytics_context=context)
    await growth_service.record_event(db, video, 'prompt_unlock', **growth_service.event_context(context))
    await db.commit()
    return result


@router.put('/api/work/videos/{video_id}/tasks')
async def replace_tasks(video_id: UUID, payload: TaskCollection, actor: Actor, db: DB):
    await import_lock(db, f'matrix:{actor.id}')
    video = await lookup(db, WorkVideo, video_id, actor, True)
    version_check(video, payload.version)
    if video.matrix_group_id:
        from app.services.matrix_service import update_group_tasks
        result = await update_group_tasks(db, actor, video, payload)
        await db.commit()
        return result
    previous = (await db.scalars(select(VideoTask).where(VideoTask.video_id == video_id).with_for_update())).all()
    if {row.id: row.version for row in previous} != payload.task_versions:
        raise HTTPException(409, '任务版本冲突，请刷新后重新编辑')
    for row in previous:
        await db.delete(row)
    rows = []
    for position, task in enumerate(payload.tasks):
        row = VideoTask(video_id=video_id, **task.model_dump(exclude={'links', 'position'}), position=position)
        row.links = [TaskLink(**link.model_dump()) for link in task.links]
        db.add(row)
        rows.append(row)
    video.version += 1
    await db.flush()
    await db.refresh(video)
    result = {'video': encode(video), 'tasks': [encode(row) for row in rows]}
    await db.commit()
    return result


@router.post('/api/work/videos/{video_id}/tasks')
async def create_task(video_id: UUID, payload: TaskInput, actor: Actor, db: DB):
    await import_lock(db, f'matrix:{actor.id}')
    video = await lookup(db, WorkVideo, video_id, actor, True)
    if video.matrix_group_id:
        raise HTTPException(409, '共享任务请使用视频任务配置整体保存')
    row = VideoTask(video_id=video_id, **payload.model_dump(exclude={'links'}))
    row.links = [TaskLink(**link.model_dump()) for link in payload.links]
    db.add(row)
    return await finish(db, row)


async def owned_task(db, identity, actor):
    await import_lock(db, f'matrix:{actor.id}')
    row = await db.scalar(select(VideoTask).join(WorkVideo).where(VideoTask.id == identity, WorkVideo.user_id == actor.id).with_for_update(of=VideoTask))
    if row is None:
        raise HTTPException(404, '任务不存在')
    video = await lookup(db, WorkVideo, row.video_id, actor)
    if video.matrix_group_id:
        raise HTTPException(409, '共享任务请使用视频任务配置整体保存')
    return row


@router.put('/api/work/tasks/{identity}')
async def update_task(identity: UUID, payload: TaskUpdate, actor: Actor, db: DB):
    row = await owned_task(db, identity, actor)
    version_check(row, payload.version)
    for key, value in payload.model_dump(exclude={'links', 'version'}).items():
        setattr(row, key, value)
    row.links = [TaskLink(**link.model_dump()) for link in payload.links]
    row.version += 1
    return await finish(db, row)


@router.delete('/api/work/tasks/{identity}', status_code=204)
async def delete_task(identity: UUID, version: Annotated[int, Query(ge=1)], actor: Actor, db: DB):
    row = await owned_task(db, identity, actor)
    version_check(row, version)
    await db.delete(row)
    await db.commit()
