import hashlib
import hmac
import random
import secrets
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.models import (AnalyticsEvent, AnalyticsDaily, AnalyticsDailyVisitor, AnalyticsMaintenance,
                        RecommendationBatch, TripleCredit, WorkCreator, WorkVideo, VideoTask, utcnow)

EVENTS = ('page_view', 'claim_open', 'eligibility_pass', 'claim_success', 'download_click',
          'prompt_unlock', 'prompt_copy', 'skill_read', 'recommendation_impression', 'recommendation_click')
BEIJING = timezone(timedelta(hours=8))


def start_date(days):
    return datetime.combine(utcnow().astimezone(BEIJING).date() - timedelta(days=days - 1),
                            datetime.min.time(), BEIJING)


def identity_hash(scope, identity):
    secret = settings.analytics_secret or settings.skill_signing_secret
    if not secret:
        return None
    return hmac.new(secret.encode(), f'{scope}\0{identity}'.encode(), hashlib.sha256).hexdigest()


def visitor_hash(video, visitor):
    return identity_hash('visitor', f'{video.user_id}\0{visitor}') or ''


async def maintain_analytics(db):
    now = utcnow()
    await db.execute(insert(AnalyticsMaintenance).values(name='retention', next_run=now).on_conflict_do_nothing())
    acquired = await db.scalar(update(AnalyticsMaintenance).where(
        AnalyticsMaintenance.name == 'retention', AnalyticsMaintenance.next_run <= now)
        .values(next_run=now + timedelta(hours=1)).returning(AnalyticsMaintenance.name))
    if acquired:
        await db.execute(delete(AnalyticsEvent).where(AnalyticsEvent.created_at < now - timedelta(days=90)))
        await db.execute(delete(RecommendationBatch).where(RecommendationBatch.expires_at < now - timedelta(days=1)))


async def aggregate_event(db, video_id, event, hashed, created_at, dimension=''):
    key = dict(video_id=video_id, day=created_at.astimezone(BEIJING).date().isoformat(),
               event=event, dimension=dimension)
    unique = None
    if hashed:
        unique = await db.scalar(insert(AnalyticsDailyVisitor).values(**key, visitor_hash=hashed)
            .on_conflict_do_nothing().returning(AnalyticsDailyVisitor.visitor_hash))
    await db.execute(insert(AnalyticsDaily).values(**key, count=1, visitors=int(unique is not None))
        .on_conflict_do_update(index_elements=['video_id', 'day', 'event', 'dimension'],
            set_={'count': AnalyticsDaily.count + 1,
                  'visitors': AnalyticsDaily.visitors + int(unique is not None)}))


async def record_event(db, video, event, visitor=None, event_id=None, device='pc', **values):
    event_id = event_id or uuid4()
    hashed = visitor_hash(video, visitor) if visitor else ''
    now = utcnow()
    result = await db.execute(insert(AnalyticsEvent).values(
        event_id=event_id, video_id=video.id, event=event, visitor_hash=hashed, device=device,
        created_at=now, **values).on_conflict_do_nothing().returning(AnalyticsEvent.event_id))
    if result.scalar_one_or_none() is not None:
        await aggregate_event(db, video.id, event, hashed, now)
        if values.get('scheme_id') and values.get('rule'):
            dimension = f'{values["scheme_id"]}|{values["rule"]}|{values["placement"]}'
            await aggregate_event(db, video.id, event, hashed, now, dimension)
        await maintain_analytics(db)
        return True
    previous = await db.get(AnalyticsEvent, event_id)
    if (previous.video_id != video.id or previous.event != event or previous.visitor_hash != hashed
            or any(getattr(previous, key) != value for key, value in values.items())):
        raise HTTPException(409, '事件标识已用于其他请求')
    return False


async def validate_recommendation(db, video, payload):
    batch = await db.get(RecommendationBatch, payload.recommendation_token or '')
    source_creator = await db.get(WorkCreator, batch.creator_id) if batch else None
    if (batch is None or batch.expires_at < utcnow() or source_creator is None
            or source_creator.user_id != video.user_id
            or batch.scheme_id != payload.scheme_id or batch.placement != payload.placement
            or str(video.id) not in batch.candidates):
        raise HTTPException(422, '推荐令牌无效、已过期或与视频及展示位置不匹配')
    return dict(scheme_id=batch.scheme_id, placement=batch.placement,
                recommendation_token=batch.token, rule=batch.candidates[str(video.id)])


async def record_claim(db, video, payload):
    hashed = identity_hash(f'toy:{video.creator_id}', payload.toy_open_id) if payload.toy_open_id and not payload.is_author else None
    attribution = {}
    previous = None
    if payload.event_id:
        from app.api.routes import import_lock
        await import_lock(db, f'claim-event:{payload.event_id}')
        previous = await db.get(AnalyticsEvent, payload.event_id)
    visitor = visitor_hash(video, payload.visitor_id) if payload.visitor_id else ''
    if previous:
        attribution = {key: getattr(previous, key) for key in ('scheme_id', 'placement', 'recommendation_token', 'rule')}
    elif payload.recommendation_click_id:
        if not payload.visitor_id:
            raise HTTPException(422, '推荐点击补录需要匿名访客标识')
        click = await db.get(AnalyticsEvent, payload.recommendation_click_id)
        if click:
            if (click.video_id != video.id or click.event != 'recommendation_click'
                    or click.visitor_hash != visitor or click.scheme_id != payload.scheme_id
                    or click.placement != payload.placement or click.recommendation_token != payload.recommendation_token
                    or click.created_at < utcnow() - timedelta(hours=24)):
                raise HTTPException(422, '推荐点击与领取不匹配或已过期')
            attribution = {key: getattr(click, key) for key in ('scheme_id', 'placement', 'recommendation_token', 'rule')}
        else:
            attribution = await validate_recommendation(db, video, payload)
        await record_event(db, video, 'recommendation_click', payload.visitor_id,
                           payload.recommendation_click_id, payload.device, **attribution)
    elif payload.recommendation_token or payload.scheme_id or payload.placement:
        raise HTTPException(422, '推荐领取补录需要明确点击事件标识')
    elif visitor:
        click = await db.scalar(select(AnalyticsEvent).where(
            AnalyticsEvent.video_id == video.id, AnalyticsEvent.visitor_hash == visitor,
            AnalyticsEvent.event == 'recommendation_click', AnalyticsEvent.rule.is_not(None),
            AnalyticsEvent.created_at >= utcnow() - timedelta(hours=24))
            .order_by(AnalyticsEvent.created_at.desc(), AnalyticsEvent.event_id.desc()).limit(1))
        if click:
            attribution = dict(scheme_id=click.scheme_id, placement=click.placement,
                               recommendation_token=click.recommendation_token, rule=click.rule)
    if not visitor:
        attribution = {}
    inserted = await record_event(db, video, 'claim_success', payload.visitor_id,
                                  payload.event_id, payload.device, **attribution)
    if not hashed:
        return None, False
    if inserted:
        await db.execute(insert(TripleCredit).values(creator_id=video.creator_id, identity_hash=hashed,
            video_id=video.id, created_at=utcnow()).on_conflict_do_nothing())
    count = await db.scalar(select(func.count()).select_from(TripleCredit).where(
        TripleCredit.creator_id == video.creator_id, TripleCredit.identity_hash == hashed))
    return count, True


async def analytics(db, user_id, days, creator_id=None, video_id=None):
    filters = [WorkVideo.user_id == user_id]
    if creator_id:
        filters.append(WorkVideo.creator_id == creator_id)
    if video_id:
        filters.append(WorkVideo.id == video_id)
    first_day = start_date(days).date().isoformat()
    rows = (await db.execute(select(AnalyticsDaily, WorkVideo).join(WorkVideo).where(
        *filters, AnalyticsDaily.day >= first_day))).all()
    unique_rows = (await db.execute(select(AnalyticsDailyVisitor).join(WorkVideo).where(
        *filters, AnalyticsDailyVisitor.day >= first_day, AnalyticsDailyVisitor.dimension == ''))).scalars().all()
    totals = {event: {'count': 0, 'visitors': 0} for event in EVENTS}
    visitors = defaultdict(set)
    day_visitors = defaultdict(set)
    rank_visitors = defaultdict(set)
    for row in unique_rows:
        visitors[row.event].add(row.visitor_hash)
        day_visitors[(row.day, row.event)].add(row.visitor_hash)
        if row.event == 'claim_success':
            rank_visitors[row.video_id].add(row.visitor_hash)
    daily = defaultdict(int)
    ranks = {}
    effects = {}
    for row, video in rows:
        if row.dimension:
            scheme, rule, placement = row.dimension.split('|')
            effect = effects.setdefault(row.dimension, dict(scheme_id=scheme, rule=rule, placement=placement,
                                                           impressions=0, clicks=0, claims=0))
            field = {'recommendation_impression': 'impressions', 'recommendation_click': 'clicks', 'claim_success': 'claims'}.get(row.event)
            if field:
                effect[field] += row.count
            continue
        totals[row.event]['count'] += row.count
        daily[(row.day, row.event)] += row.count
        if row.event == 'claim_success':
            ranks[str(video.id)] = {'video_id': str(video.id), 'bvid': video.bvid, 'title': video.title,
                'creator_id': str(video.creator_id), 'claims': len(rank_visitors[video.id])}
    for event in totals:
        totals[event]['visitors'] = len(visitors[event])
    all_credits = (await db.scalars(select(TripleCredit).join(WorkVideo, WorkVideo.id == TripleCredit.video_id)
                                    .where(*filters))).all()
    return {'totals': totals, 'daily': [{'date': day, 'event': event, 'count': count,
                'visitors': len(day_visitors[(day, event)])} for (day, event), count in sorted(daily.items())],
        'ranking': sorted(ranks.values(), key=lambda x: (-x['claims'], x['video_id'])),
        'recommendation_effects': [effects[key] for key in sorted(effects)],
        'triple_users': len({(row.creator_id, row.identity_hash) for row in all_credits}),
        'triple_total': len(all_credits), 'identity_available': bool(settings.analytics_secret or settings.skill_signing_secret),
        'identity_note': '互动由客户端 SDK 上报，未经服务端独立验证。UV 仅按工作空间匿名 visitor_id 去重，缺少 visitor_id 时仅计次数、不计 UV；三连按作者与 Toy 范围内身份及视频去重累计，不代表跨 Toy 同一用户。缺少身份或服务端密钥时不累计三连；缺少服务端密钥时不统计 UV 或推荐领取归因。推荐领取优先使用请求携带的明确点击并幂等补录，未携带时使用同一访客、同一视频24小时内最近一次通过令牌验证的点击。仅有曝光不计点击或归因。'}


async def resource_videos(db, creator):
    return list((await db.scalars(select(WorkVideo).where(WorkVideo.creator_id == creator.id,
        WorkVideo.user_id == creator.user_id, select(VideoTask.id).where(VideoTask.video_id == WorkVideo.id).exists())
        .order_by(WorkVideo.published_at.desc(), WorkVideo.id))).all())


async def claim_counts(db, videos, days):
    if not videos:
        return {}
    rows = (await db.execute(select(AnalyticsDailyVisitor.video_id, func.count(func.distinct(AnalyticsDailyVisitor.visitor_hash)))
        .where(AnalyticsDailyVisitor.video_id.in_([v.id for v in videos]), AnalyticsDailyVisitor.event == 'claim_success',
               AnalyticsDailyVisitor.dimension == '', AnalyticsDailyVisitor.day >= start_date(days).date().isoformat())
        .group_by(AnalyticsDailyVisitor.video_id))).all()
    return dict(rows)


def sample_recommendations(rules, pools, count, rng=None):
    rng = rng or random.SystemRandom()
    if all(rule.get('quota') is not None for rule in rules):
        return sample_quota_recommendations(rules, pools, count, rng)
    chosen, used = [], set()
    while len(chosen) < count:
        available = [(rule, [item for item in pool if item['video_id'] not in used]) for rule, pool in zip(rules, pools)
                     if rule['probability'] > 0]
        available = [(rule, pool) for rule, pool in available if pool]
        if not available:
            break
        rule, pool = rng.choices(available, weights=[rule['probability'] for rule, _ in available], k=1)[0]
        item = rng.choices(pool, weights=[item.get('weight', 1) for item in pool], k=1)[0]
        used.add(item['video_id'])
        chosen.append({**{k: v for k, v in item.items() if k != 'weight'}, 'rule': rule['kind']})
    return chosen


def sample_quota_recommendations(rules, pools, count, rng):
    # Match each requested slot to a unique video. Reassignment lets overlapping
    # pools satisfy their quotas whenever there are enough distinct candidates.
    candidates = []
    for rule, pool in zip(rules, pools):
        remaining = list(pool)
        ordered = []
        while remaining:
            item = rng.choices(remaining, weights=[item.get('weight', 1) for item in remaining], k=1)[0]
            ordered.append(item)
            remaining.remove(item)
        candidates.append(ordered)
    slots = [index for index, rule in enumerate(rules) for _ in range(rule['quota'])]
    assigned, owners = {}, {}

    def assign(slot, seen):
        for item in candidates[slots[slot]]:
            identity = item['video_id']
            if identity in seen:
                continue
            seen.add(identity)
            previous = owners.get(identity)
            if previous is None or assign(previous, seen):
                owners[identity] = slot
                assigned[slot] = item
                return True
        return False

    for slot in sorted(range(len(slots)), key=lambda slot: len(candidates[slots[slot]])):
        assign(slot, set())
    chosen = [{**{k: v for k, v in assigned[slot].items() if k != 'weight'},
               'rule': rules[slots[slot]]['kind']} for slot in sorted(assigned)]
    # Fill unavailable slots from the other enabled pools, preserving deduplication.
    for index, rule in enumerate(rules):
        if not rule['quota']:
            continue
        for item in candidates[index]:
            if len(chosen) >= count:
                return chosen
            if item['video_id'] not in owners:
                owners[item['video_id']] = -1
                chosen.append({**{k: v for k, v in item.items() if k != 'weight'}, 'rule': rule['kind']})
    return chosen


async def recommend(db, creator, scheme, exclude):
    videos = [video for video in await resource_videos(db, creator) if video.id != exclude]
    specified_ids = {UUID(item['video_id']) for rule in scheme.rules if rule['kind'] == 'selected' for item in rule['items']}
    specified = list((await db.scalars(select(WorkVideo).where(
        WorkVideo.user_id == creator.user_id, WorkVideo.id.in_(specified_ids),
        True if scheme.allow_cross_creator else WorkVideo.creator_id == creator.id,
        select(VideoTask.id).where(VideoTask.video_id == WorkVideo.id).exists(),
        WorkVideo.id != exclude if exclude else True))).all()) if specified_ids else []
    target_ids = {video.creator_id for video in specified if video.creator_id != creator.id}
    destinations = dict((await db.execute(select(WorkCreator.id, WorkCreator.toy_url).where(
        WorkCreator.user_id == creator.user_id, WorkCreator.id.in_(target_ids),
        WorkCreator.toy_url.is_not(None)))).all()) if target_ids else {}
    specified = [v for v in specified if v.creator_id == creator.id or v.creator_id in destinations]
    pools = []
    for rule in scheme.rules:
        if rule['kind'] == 'latest':
            selected = videos[:rule['limit']]
            weights = {}
        elif rule['kind'] == 'hot':
            counts = await claim_counts(db, videos, rule['days'])
            selected = sorted([v for v in videos if counts.get(v.id, 0)], key=lambda v: (-counts[v.id], str(v.id)))[:rule['limit']]
            weights = {}
        else:
            weights = {item['video_id']: item['weight'] for item in rule['items']}
            selected = [v for v in specified if str(v.id) in weights]
        pools.append([{'video_id': str(v.id), 'bvid': v.bvid, 'title': v.title, 'cover_url': v.cover_url,
                       'weight': weights.get(str(v.id), 1)} for v in selected])
    items = sample_recommendations(scheme.rules, pools, scheme.count)
    used = {item['video_id'] for item in items}
    # Configured rules take priority. Fill remaining places from this author's
    # other claimable resources, newest first, including for legacy schemes.
    for video in videos:
        if len(items) >= scheme.count:
            break
        if str(video.id) in used:
            continue
        items.append({'video_id': str(video.id), 'bvid': video.bvid, 'title': video.title,
                      'cover_url': video.cover_url, 'rule': 'latest'})
        used.add(str(video.id))
    from app.api.routes import public_resource
    from app.services.resource_entry_service import create_entry, entry_url
    by_id = {str(video.id): video for video in [*videos, *specified]}
    for item in items:
        video = by_id[item['video_id']]
        item.update(public_resource(video))
        item['same_creator'] = video.creator_id == creator.id
        if not item['same_creator']:
            item['entry'] = await create_entry(video, db)
            item['toy_url'] = entry_url(destinations[video.creator_id], item['entry'])
    return items


async def recommendation_batch(db, creator, scheme, items, placement):
    token = secrets.token_hex(32)
    expires_at = utcnow() + timedelta(hours=24)
    db.add(RecommendationBatch(token=token, creator_id=creator.id, scheme_id=scheme.id,
        placement=placement, candidates={item['video_id']: item['rule'] for item in items},
        expires_at=expires_at))
    await maintain_analytics(db)
    await db.commit()
    return token, expires_at
