from datetime import datetime, timezone
import re
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas import CreatorInput, VideoInput


async def fetch_data(path, params):
    try:
        async with httpx.AsyncClient(timeout=15, headers={
            'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.bilibili.com/',
        }) as client:
            response = await client.get(f'https://api.bilibili.com{path}', params=params)
            response.raise_for_status()
            payload = response.json()
        if payload.get('code') != 0 or not isinstance(payload.get('data'), dict):
            raise HTTPException(502, 'B 站接口拒绝请求或资源不可用，请稍后重试')
        return payload['data']
    except httpx.TimeoutException:
        raise HTTPException(504, 'B 站请求超时，请稍后重试') from None
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        raise HTTPException(502, 'B 站响应无效或连接失败，请稍后重试') from None


async def read_creator(uid):
    data = await fetch_data('/x/web-interface/card', {'mid': uid})
    try:
        card = data['card']
        official = card.get('Official') or {}
        result = CreatorInput(
            uid=str(card['mid']), name=card['name'], followers=card['fans'],
            avatar_url=card.get('face') or '', signature=card.get('sign') or '',
            archive_count=data.get('archive_count', 0), total_likes=data.get('like_num', 0),
            official_role=official.get('role', 0), official_title=official.get('title') or '',
            official_description=official.get('desc') or '', official_type=official.get('type', -1),
        )
        if result.uid != uid:
            raise ValueError('UID mismatch')
        return result
    except (KeyError, TypeError, ValueError, ValidationError):
        raise HTTPException(502, 'B 站账号资料不完整') from None


async def read_video(bvid, creator_id, uid):
    data = await fetch_data('/x/web-interface/view', {'bvid': bvid})
    try:
        if str(data['owner']['mid']) != uid or data['bvid'] != bvid:
            raise HTTPException(422, '视频不属于所选 UP 主')
        return VideoInput(creator_id=creator_id, bvid=bvid, title=data['title'],
                          category=data['tname'], views=data['stat']['view'], likes=data['stat']['like'],
                          published_at=datetime.fromtimestamp(data['pubdate'], timezone.utc))
    except (KeyError, TypeError, ValueError, OverflowError, ValidationError):
        raise HTTPException(502, 'B 站视频资料不完整') from None


async def read_latest_videos(uid, creator_id):
    data = await fetch_data('/x/space/arc/search', {'mid': uid, 'pn': 1, 'ps': 30, 'order': 'pubdate'})
    try:
        rows = data['list']['vlist']
        if not isinstance(rows, list) or len(rows) > 30:
            raise ValueError('Invalid video list')
        bvids = [row['bvid'] for row in rows]
        if any(not isinstance(bvid, str) or len(bvid) != 12 or not bvid.startswith('BV') or not bvid.isalnum() for bvid in bvids):
            raise ValueError('Invalid BV identifier')
    except (KeyError, TypeError, ValueError):
        raise HTTPException(502, 'B 站视频列表无效') from None
    return [await read_video(bvid, creator_id, uid) for bvid in dict.fromkeys(bvids)]


async def resolve_video_input(value):
    value = value.strip()
    if re.fullmatch(r'BV[a-zA-Z0-9]{10}', value):
        return value
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise HTTPException(422, '请输入 BV 号或有效的 B 站视频链接') from None
    if parsed.scheme not in ('http', 'https') or parsed.username or parsed.password or port:
        raise HTTPException(422, '请输入 BV 号或有效的 B 站视频链接')
    if parsed.hostname == 'b23.tv' and re.fullmatch(r'/[a-zA-Z0-9]+/?', parsed.path):
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                response = await client.get(value)
            target = response.headers.get('location', '')
            if response.is_redirect and urlsplit(target).hostname in ('www.bilibili.com', 'bilibili.com', 'm.bilibili.com'):
                return await resolve_video_input(target)
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, '短链解析失败，请稍后重试') from None
        raise HTTPException(422, '短链未指向有效的 B 站视频')
    match = re.fullmatch(r'/video/(BV[a-zA-Z0-9]{10})/?', parsed.path)
    if parsed.hostname not in ('www.bilibili.com', 'bilibili.com', 'm.bilibili.com') or not match:
        raise HTTPException(422, '请输入 BV 号或有效的 B 站视频链接')
    return match[1]


async def read_video_with_creator(value):
    bvid = await resolve_video_input(value)
    data = await fetch_data('/x/web-interface/view', {'bvid': bvid})
    try:
        uid = str(data['owner']['mid'])
        profile = await read_creator(uid)
        if data['bvid'] != bvid:
            raise ValueError('BV mismatch')
        video = VideoInput(creator_id=uuid4(), bvid=bvid, title=data['title'], category=data['tname'],
                           views=data['stat']['view'], likes=data['stat']['like'],
                           published_at=datetime.fromtimestamp(data['pubdate'], timezone.utc))
        return profile, video
    except (KeyError, TypeError, ValueError, OverflowError, ValidationError):
        raise HTTPException(502, 'B 站视频资料不完整') from None


async def verify_triple(bvid: str):
    raise HTTPException(501, '三连校验尚未实现，需要请求者的 B 站身份与授权凭据')
