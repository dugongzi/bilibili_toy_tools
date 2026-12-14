import re
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select

from app.auth import Actor, DB
from app.models import AnalyticsEvent, RecommendationScheme, WorkCreator, WorkVideo
from app.schemas import BatchImport, BatchPreview, PublicEvent, RecommendationInput, RecommendationUpdate, VideoLinkImport
from app.services.public_images import thumbnail
from app.services import bili_service, growth_service as growth, resource_entry_service

router = APIRouter()
def valid_days(days: int = 7):
    if days not in (1, 3, 7, 30, 90):
        raise HTTPException(422, '天数仅支持1、3、7、30、90')
    return days


Days = Annotated[int, Depends(valid_days)]


async def entry_creator(entry, db):
    from app.api.routes import public_video
    mapping = await resource_entry_service.parse_entry(entry, db)
    if mapping is None:
        raise HTTPException(404, '资源链接无效或已失效')
    video = await public_video(mapping.video_id, db)
    return await db.get(WorkCreator, video.creator_id)


@router.get('/api/work/analytics')
async def analytics(actor: Actor, db: DB, days: Days = 7, creator_id: UUID | None = None, video_id: UUID | None = None):
    return await growth.analytics(db, actor.id, days, creator_id, video_id)


@router.post('/api/public/videos/{video_id}/events')
async def event(video_id: UUID, payload: PublicEvent, db: DB):
    from app.api.routes import public_video, import_lock
    video = await public_video(video_id, db)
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
    inserted = await growth.record_event(db, video, payload.event, payload.visitor_id, payload.event_id,
        payload.device, **attribution)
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
