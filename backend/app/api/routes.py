import asyncio
import json
import secrets
from contextlib import suppress
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from app.db import SessionLocal
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.concurrency import run_in_threadpool

from app.auth import Actor, Admin, COOKIE, DB, check_password, current_user, hash_password, token_hash
from app.config import settings
from app.models import BenchmarkCategory, BenchmarkCreator, BenchmarkVideo, Session, TaskLink, User, VideoTask, WorkCreator, WorkVideo, utcnow
from app.schemas import CategoryInput, CategoryUpdate, CreatorImport, CreatorInput, CreatorUpdate, Login, TaskCollection, TaskInput, TaskUpdate, UserInput, UserUpdate, VideoImport, VideoInput, VideoLinkImport, VideoUpdate
from app.services import bili_service

router = APIRouter()
Space = Literal['work', 'benchmark']
Page = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]


def encode(row):
    data = {column.name: getattr(row, column.name) for column in row.__table__.columns if column.name not in ('password_hash', 'token_hash', 'user_id')}
    if isinstance(row, BenchmarkCreator):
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
    if model in (WorkCreator, WorkVideo):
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


async def categories_for(db, ids):
    ids = set(ids)
    categories = list((await db.scalars(select(BenchmarkCategory).where(BenchmarkCategory.id.in_(ids)).with_for_update())).all())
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
            statement = statement.where(model.categories.any(BenchmarkCategory.id == category_id))
    return await listing(db, statement, page, page_size)


@router.post('/api/{space}/creators')
async def create_creator(space: Space, payload: CreatorInput, actor: Actor, db: DB):
    model = WorkCreator if space == 'work' else BenchmarkCreator
    await import_lock(db, f'{space}:creator:{actor.id if space == "work" else "shared"}:{payload.uid}')
    statement = select(model).where(model.uid == payload.uid)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
        if payload.category_ids:
            raise HTTPException(422, '工作账号不支持对标分类')
    existing = await db.scalar(statement)
    if existing:
        return encode(existing)
    row = model(**payload.model_dump(exclude={'category_ids'}))
    if space == 'work':
        row.user_id = actor.id
    else:
        row.created_by = row.updated_by = actor.id
        row.created_by_name = row.updated_by_name = actor.name
        row.categories = await categories_for(db, payload.category_ids)
    db.add(row)
    return await finish(db, row)


@router.post('/api/{space}/creators/import')
async def import_creator(space: Space, payload: CreatorImport, actor: Actor, db: DB):
    model = WorkCreator if space == 'work' else BenchmarkCreator
    statement = select(model).where(model.uid == payload.uid)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    existing = await db.scalar(statement)
    if existing:
        return encode(existing)
    profile = await bili_service.read_creator(payload.uid)
    return await create_creator(space, profile, actor, db)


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
                        await report({'stage': 'complete', **state, 'synced_count': result['synced_count'], 'result': result})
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
        values = video.model_dump()
        if existing:
            if existing.creator_id != row.id:
                raise HTTPException(409, '视频已关联其他账号')
            for key, value in values.items():
                setattr(existing, key, value)
            existing.version += 1
        else:
            if space == 'work':
                values['user_id'] = actor.id
            db.add(model(**values))
    if space == 'benchmark':
        row.updated_by, row.updated_by_name = actor.id, actor.name
    row.version += 1
    result = await finish(db, row)
    return {**result, 'synced_count': len(videos)}


@router.get('/api/{space}/creators/{identity}')
async def get_creator(space: Space, identity: UUID, actor: Actor, db: DB):
    return encode(await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, identity, actor))


@router.put('/api/{space}/creators/{identity}')
async def update_creator(space: Space, identity: UUID, payload: CreatorUpdate, actor: Actor, db: DB):
    row = await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, identity, actor, True)
    version_check(row, payload.version)
    row.name, row.followers = payload.name, payload.followers
    if space == 'benchmark':
        row.categories = await categories_for(db, payload.category_ids)
        row.updated_by, row.updated_by_name = actor.id, actor.name
    elif payload.category_ids:
        raise HTTPException(422, '工作账号不支持对标分类')
    row.version += 1
    return await finish(db, row)


@router.delete('/api/{space}/creators/{identity}', status_code=204)
async def delete_creator(space: Space, identity: UUID, version: Annotated[int, Query(ge=1)], actor: Actor, db: DB):
    row = await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, identity, actor, True)
    version_check(row, version)
    await db.delete(row)
    await db.commit()


@router.get('/api/benchmark/categories')
async def categories(actor: Actor, db: DB, page: Page = 1, page_size: Size = 50):
    return await listing(db, select(BenchmarkCategory), page, page_size)


@router.post('/api/benchmark/categories')
async def create_category(payload: CategoryInput, actor: Actor, db: DB):
    row = BenchmarkCategory(name=payload.name, created_by=actor.id, updated_by=actor.id)
    db.add(row)
    return await finish(db, row)


@router.put('/api/benchmark/categories/{identity}')
async def update_category(identity: UUID, payload: CategoryUpdate, actor: Actor, db: DB):
    row = await lookup(db, BenchmarkCategory, identity, actor, True)
    version_check(row, payload.version)
    row.name, row.updated_by = payload.name, actor.id
    row.version += 1
    return await finish(db, row)


@router.delete('/api/benchmark/categories/{identity}', status_code=204)
async def delete_category(identity: UUID, version: Annotated[int, Query(ge=1)], actor: Actor, db: DB):
    row = await lookup(db, BenchmarkCategory, identity, actor, True)
    version_check(row, version)
    await db.delete(row)
    await db.commit()


@router.get('/api/{space}/videos')
async def videos(space: Space, actor: Actor, db: DB, page: Page = 1, page_size: Size = 50, creator_id: UUID | None = None):
    model = WorkVideo if space == 'work' else BenchmarkVideo
    statement = select(model)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    if creator_id:
        statement = statement.where(model.creator_id == creator_id)
    return await listing(db, statement, page, page_size)


@router.post('/api/{space}/videos')
async def create_video(space: Space, payload: VideoInput, actor: Actor, db: DB):
    model = WorkVideo if space == 'work' else BenchmarkVideo
    await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, payload.creator_id, actor, True)
    await import_lock(db, f'{space}:video:{actor.id if space == "work" else "shared"}:{payload.bvid}')
    statement = select(model).where(model.bvid == payload.bvid)
    if space == 'work':
        statement = statement.where(model.user_id == actor.id)
    existing = await db.scalar(statement)
    if existing:
        if existing.creator_id != payload.creator_id:
            raise HTTPException(409, '该视频已关联其他 UP 主')
        return encode(existing)
    values = payload.model_dump()
    if space == 'work':
        values['user_id'] = actor.id
    row = model(**values)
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
    return await create_video(space, video, actor, db)


@router.post('/api/work/videos/preview')
async def preview_work_video(payload: VideoLinkImport, actor: Actor):
    profile, video = await bili_service.read_video_with_creator(payload.input)
    return {'creator': profile.model_dump(exclude={'category_ids'}),
            'video': video.model_dump(exclude={'creator_id'})}


@router.post('/api/work/videos/import-link')
async def import_work_video(payload: VideoLinkImport, actor: Actor, db: DB):
    profile, video = await bili_service.read_video_with_creator(payload.input)
    await import_lock(db, f'work:creator:{actor.id}:{profile.uid}')
    creator = await db.scalar(select(WorkCreator).where(WorkCreator.user_id == actor.id, WorkCreator.uid == profile.uid).with_for_update())
    if creator is None:
        creator = WorkCreator(user_id=actor.id, **profile.model_dump(exclude={'category_ids'}))
        db.add(creator)
        await db.flush()
    else:
        for key, value in profile.model_dump(exclude={'uid', 'name', 'category_ids'}).items():
            setattr(creator, key, value)
        creator.version += 1
    video.creator_id = creator.id
    result = await create_video('work', video, actor, db)
    await db.commit()
    return result


@router.get('/api/{space}/videos/{identity}')
async def get_video(space: Space, identity: UUID, actor: Actor, db: DB):
    return encode(await lookup(db, WorkVideo if space == 'work' else BenchmarkVideo, identity, actor))


@router.put('/api/{space}/videos/{identity}')
async def update_video(space: Space, identity: UUID, payload: VideoUpdate, actor: Actor, db: DB):
    row = await lookup(db, WorkVideo if space == 'work' else BenchmarkVideo, identity, actor, True)
    version_check(row, payload.version)
    if 'creator_id' in payload.model_fields_set:
        await lookup(db, WorkCreator if space == 'work' else BenchmarkCreator, payload.creator_id, actor, True)
    values = payload.model_dump(exclude={'version'}, exclude_unset=True)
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


@router.get('/api/work/videos/{video_id}/tasks')
async def tasks(video_id: UUID, actor: Actor, db: DB, page: Page = 1, page_size: Size = 50):
    await lookup(db, WorkVideo, video_id, actor)
    return await listing(db, select(VideoTask).where(VideoTask.video_id == video_id), page, page_size)


@router.put('/api/work/videos/{video_id}/tasks')
async def replace_tasks(video_id: UUID, payload: TaskCollection, actor: Actor, db: DB):
    video = await lookup(db, WorkVideo, video_id, actor, True)
    version_check(video, payload.version)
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
    await lookup(db, WorkVideo, video_id, actor, True)
    row = VideoTask(video_id=video_id, **payload.model_dump(exclude={'links'}))
    row.links = [TaskLink(**link.model_dump()) for link in payload.links]
    db.add(row)
    return await finish(db, row)


async def owned_task(db, identity, actor):
    row = await db.scalar(select(VideoTask).join(WorkVideo).where(VideoTask.id == identity, WorkVideo.user_id == actor.id).with_for_update(of=VideoTask))
    if row is None:
        raise HTTPException(404, '任务不存在')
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
