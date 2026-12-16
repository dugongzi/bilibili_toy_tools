import re
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, Request
from sqlalchemy import func, select

from app.auth import Actor, DB
from app.services import acquisition
from app.models import AnalyticsEvent, RecommendationScheme, WorkCreator, WorkVideo, VideoTask
from app.schemas import BatchImport, BatchPreview, PublicEvent, RecommendationInput, RecommendationUpdate, VideoLinkImport
from app.services.public_images import thumbnail
from app.services import bili_service, growth_service as growth, resource_entry_service

router = APIRouter()
def valid_days(days: int = 7):
    if days not in (1, 3, 7, 30, 90):
        raise HTTPException(422, '天数仅支持1、3、7、30、90')
    return days


Days = Annotated[int, Depends(valid_days)]


@router.get('/api/work/analytics/acquisition')
async def acquisition_report(actor: Actor, db: DB, days: Annotated[int, Query(ge=1, le=90)] = 90):
    return await acquisition.report(db, actor.id, days)


@router.post('/api/work/analytics/acquisition')
async def import_acquisition(actor: Actor, db: DB, rows: list[dict]):
    try:
        return {'records': await acquisition.save(db, actor.id, rows)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/api/work/analytics/acquisition/sync')
async def sync_acquisition(actor: Actor, db: DB):
    try:
        return {'records': await acquisition.sync(db, actor.id)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except acquisition.WpsQueryError as exc:
        raise HTTPException(502, str(exc)) from exc


async def entry_creator(entry, db):
    from app.api.routes import public_video
    mapping = await resource_entry_service.parse_entry(entry, db)
    if mapping is None:
        raise HTTPException(404, '资源链接无效或已失效')
    video = await public_video(mapping.video_id, db)
    return await db.get(WorkCreator, video.creator_id)


@router.get('/api/work/analytics')
async def analytics(actor: Actor, db: DB, days: Days = 7, creator_id: UUID | None = None, video_id: UUID | None = None,
                    source: Literal['production', 'test', 'all'] = 'production'):
    return await growth.analytics(db, actor.id, days, creator_id, video_id, None if source == 'all' else source)


@router.get('/api/work/analytics/events')
async def analytics_events(actor: Actor, db: DB, days: Days = 7, creator_id: UUID | None = None,
                           video_id: UUID | None = None, event: str | None = None,
                           offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                           source: Literal['production', 'test', 'all'] = 'production',
                           start: datetime | None = None, end: datetime | None = None,
                           before_time: datetime | None = None, before_id: UUID | None = None,
                           task_id: UUID | None = None):
    if event and event not in growth.EVENTS:
        raise HTTPException(422, '无效的事件类型')
    for value in (start, end, before_time):
        if value is not None and value.utcoffset() is None:
            raise HTTPException(422, '时间必须包含时区')
    if bool(before_time) != bool(before_id):
        raise HTTPException(422, '分页游标字段必须同时提供')
    if start and start < growth.utcnow() - timedelta(days=90):
        raise HTTPException(422, '明细查询仅支持最近 90 天')
    if start and end and start > end:
        raise HTTPException(422, '开始时间不能晚于结束时间')
    return await growth.analytics_events(db, actor.id, days, creator_id, video_id, event, offset, limit,
        None if source == 'all' else source, start, end, before_time, before_id, task_id)


@router.post('/api/public/videos/{video_id}/events')
async def event(video_id: UUID, payload: PublicEvent, db: DB):
    from app.api.routes import public_video
    video = await public_video(video_id, db)
    return await record_client_event(video, payload, db)


@router.post('/api/local-preview/videos/{video_id}/events')
async def preview_event(video_id: UUID, payload: PublicEvent, request: Request, actor: Actor, db: DB):
    from app.api.routes import require_local_preview, lookup
    require_local_preview(request)
    video = await lookup(db, WorkVideo, video_id, actor)
    return await record_client_event(video, payload, db, source='test')


async def record_client_event(video, payload, db, source='production'):
    from app.api.routes import import_lock
    hashed = growth.visitor_hash(video, payload.visitor_id)
    await import_lock(db, f'event-rate:{video.user_id}:{hashed}')
    existing = await db.get(AnalyticsEvent, payload.event_id)
    if existing is None:
        recent = await db.scalar(select(func.count()).select_from(AnalyticsEvent).join(WorkVideo).where(
            WorkVideo.user_id == video.user_id, AnalyticsEvent.visitor_hash == hashed,
            AnalyticsEvent.created_at >= growth.utcnow() - growth.timedelta(minutes=1)))
        if recent >= 120:
            raise HTTPException(429, '事件过于频繁，请稍后重试')
    attribution = {}
    if payload.event.startswith('recommendation_'):
        attribution = await growth.validate_recommendation(db, video, payload)
    elif payload.scheme_id or payload.recommendation_token:
        raise HTTPException(422, '普通事件不接受推荐方案关联')
    if payload.task_id:
        task = await db.get(VideoTask, payload.task_id)
        if task is None or task.video_id != video.id:
            raise HTTPException(422, '任务与视频不匹配')
    if payload.claim_id:
        claim = await db.get(AnalyticsEvent, payload.claim_id)
        if (claim is None or claim.video_id != video.id or claim.event != 'claim_success'
                or claim.visitor_hash != hashed or claim.source != source):
            raise HTTPException(422, '领取记录与访客或视频不匹配')
    if (payload.event == 'claim_failed') != bool(payload.reason):
        raise HTTPException(422, '失败事件必须提供原因，其他事件不能携带失败原因')
    # Retries retain their original linkage, including older unlinked events.
    if existing is not None and not payload.claim_id:
        claim_id, task_id, evidence = existing.claim_id, payload.task_id or existing.task_id, {}
    else:
        claim_id, task_id, evidence = await growth.resolve_client_claim(db, video, payload.event,
            hashed, source, growth.utcnow(), payload.claim_id, payload.task_id)
    snapshot = {'title': video.title, 'bvid': video.bvid, 'creator_id': str(video.creator_id), **evidence}
    inserted = await growth.record_event(db, video, payload.event, payload.visitor_id, payload.event_id,
        payload.device, source=source, task_id=task_id, claim_id=claim_id,
        reason=payload.reason, channel=payload.channel, snapshot=snapshot, **attribution)
    await db.commit()
    return {'accepted': True, 'duplicate': not inserted,
            'attribution_note': '领取优先归因于请求携带的明确点击，同一访客、同一视频且在24小时内通过推荐令牌验证，支持幂等补录。未携带点击时使用最近一次已验证点击，仅有曝光令牌不算点击。'}


@router.get('/api/public/entry/{entry}/ranking')
async def ranking(entry: str, db: DB, days: Days = 7):
    creator = await entry_creator(entry, db)
    videos = await growth.resource_videos(db, creator)
    counts = await growth.claim_counts(db, videos, days)
    return {'items': [{'video_id': str(v.id), 'bvid': v.bvid, 'title': v.title,
                       'claims': counts.get(v.id, 0), 'cover_url': thumbnail(v.cover_url)}
                      for v in sorted(videos, key=lambda v: (-counts.get(v.id, 0), str(v.id)))]}


@router.get('/api/work/recommendations')
async def schemes(actor: Actor, db: DB):
    from app.api.routes import encode
    rows = (await db.scalars(select(RecommendationScheme).where(RecommendationScheme.user_id == actor.id)
                            .order_by(RecommendationScheme.created_at, RecommendationScheme.id))).all()
    return {'items': [encode(row) for row in rows]}


async def save_scheme(payload, actor, db, identity=None):
    from app.api.routes import encode, import_lock, version_check
    await import_lock(db, f'recommendations:{actor.id}')
    row = None
    if identity:
        row = await db.scalar(select(RecommendationScheme).where(RecommendationScheme.id == identity,
                                RecommendationScheme.user_id == actor.id).with_for_update())
        if row is None:
            raise HTTPException(404, '推荐方案不存在')
        version_check(row, payload.version)
    creator_ids = set(payload.creator_ids)
    owned = set((await db.scalars(select(WorkCreator.id).where(WorkCreator.id.in_(creator_ids),
                                                              WorkCreator.user_id == actor.id))).all())
    if owned != creator_ids:
        raise HTTPException(422, '作者不属于当前工作空间')
    selected = {item.video_id for rule in payload.rules for item in rule.items}
    owned_videos = set((await db.scalars(select(WorkVideo.id).where(WorkVideo.id.in_(selected),
                                                                  WorkVideo.user_id == actor.id))).all())
    if selected != owned_videos:
        raise HTTPException(422, '视频不属于当前工作空间')
    others = (await db.scalars(select(RecommendationScheme).where(RecommendationScheme.user_id == actor.id,
                                                                RecommendationScheme.enabled.is_(True)))).all()
    if payload.enabled and any(other.id != identity and creator_ids.intersection(UUID(i) for i in other.creator_ids) for other in others):
        raise HTTPException(409, '同一作者最多启用一个推荐方案')
    values = payload.model_dump(mode='json', exclude={'version'})
    if row is None:
        row = RecommendationScheme(user_id=actor.id, **values)
        db.add(row)
    else:
        for key, value in values.items():
            setattr(row, key, value)
        row.version += 1
    await db.flush()
    result = encode(row)
    await db.commit()
    return result


@router.post('/api/work/recommendations')
async def create_scheme(payload: RecommendationInput, actor: Actor, db: DB):
    return await save_scheme(payload, actor, db)


@router.put('/api/work/recommendations/{identity}')
async def update_scheme(identity: UUID, payload: RecommendationUpdate, actor: Actor, db: DB):
    return await save_scheme(payload, actor, db, identity)


@router.delete('/api/work/recommendations/{identity}', status_code=204)
async def delete_scheme(identity: UUID, version: Annotated[int, Query(ge=1)], actor: Actor, db: DB):
    from app.api.routes import import_lock, version_check
    await import_lock(db, f'recommendations:{actor.id}')
    row = await db.scalar(select(RecommendationScheme).where(RecommendationScheme.id == identity,
                            RecommendationScheme.user_id == actor.id).with_for_update())
    if row is None:
        raise HTTPException(404, '推荐方案不存在')
    version_check(row, version)
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


@router.get('/api/public/entry/{entry}/recommendations')
async def recommendations(entry: str, db: DB, placement: Literal['library', 'claim'], exclude_video_id: UUID | None = None):
    creator = await entry_creator(entry, db)
    rows = (await db.scalars(select(RecommendationScheme).where(RecommendationScheme.user_id == creator.user_id,
                                                               RecommendationScheme.enabled.is_(True)))).all()
    scheme = next((row for row in rows if str(creator.id) in row.creator_ids), None)
    if scheme is None:
        return {'scheme_id': None, 'items': []}
    items = await growth.recommend(db, creator, scheme, exclude_video_id)
    token, expires_at = await growth.recommendation_batch(db, creator, scheme, items, placement)
    return {'scheme_id': str(scheme.id), 'items': items, 'recommendation_token': token, 'expires_at': expires_at}


async def batch_videos(bvids, actor, db, preview):
    from app.api.routes import import_work_video_profile
    actor = SimpleNamespace(id=actor.id, name=actor.name)
    items = []
    for bvid in dict.fromkeys(bvids):
        try:
            existing = await db.scalar(select(WorkVideo).where(WorkVideo.user_id == actor.id, WorkVideo.bvid == bvid))
            if existing:
                items.append({'bvid': bvid, 'status': 'exists', 'title': existing.title, 'owner_name': existing.owner_name})
                continue
            profile, video = await bili_service.read_video_with_creator(bvid)
            if preview:
                status = 'new'
            else:
                result, created = await import_work_video_profile(profile, video, actor, db, skip_existing=True)
                status = 'imported' if created else 'exists'
            items.append({'bvid': bvid, 'status': status, 'title': video.title if preview else result['title'],
                          'owner_name': profile.name if preview else result['owner_name']})
        except Exception as exc:
            await db.rollback()
            message = str(exc.detail) if isinstance(exc, HTTPException) else '导入失败，请稍后重试'
            items.append({'bvid': bvid, 'status': 'error', 'title': '', 'owner_name': '', 'error': message})
    return {'items': items, 'total': len(items)}


@router.post('/api/work/videos/batch-preview')
async def batch_preview(payload: BatchPreview, actor: Actor, db: DB):
    bvids = list(dict.fromkeys(re.findall(r'BV[a-zA-Z0-9]{10}(?![a-zA-Z0-9])', payload.text)))
    if len(bvids) > 100:
        raise HTTPException(422, '最多支持100个唯一BV号')
    return await batch_videos(bvids, actor, db, True)


@router.post('/api/work/videos/batch-import')
async def batch_import(payload: BatchImport, actor: Actor, db: DB):
    return await batch_videos(payload.bvids, actor, db, False)
