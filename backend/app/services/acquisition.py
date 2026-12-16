import asyncio
import json
import logging
import os
import re
from time import monotonic
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import and_, select
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.db import SessionLocal
from app.models import Acquisition, User, utcnow
from app.services import runtime_logs
from app.services.wps_query import WpsQueryClient, WpsQueryError


def channels(config):
    result = {}
    for field, label in [('download_url', 'Windows'), ('download_url_macos', 'macOS'),
                         ('h5_url', '新人活动'), ('official_url', '官网')]:
        try:
            query = parse_qs(urlsplit(config.get(field) or '').query)
        except ValueError:
            continue
        value = query.get('utm_content', [''])[0].lower()
        if field == 'download_url':
            filename = query.get('response-content-disposition', [''])[0]
            match = re.search(r'xingdoukeji(download\d+)_setup', filename, re.I)
            if match:
                value = match[1].lower()
        elif field == 'h5_url':
            value = re.sub(r'-xingdoukejidownload\d+_setup-x64\.exe$', '', value)
        if re.fullmatch('[a-z0-9_-]{1,100}', value):
            result.setdefault(value, []).append(label)
    return result


def normalize(rows, allowed):
    if not isinstance(rows, list) or not rows or len(rows) > 20000:
        raise ValueError('请提供 1 至 20000 条 WPS 查询记录')
    result = {}
    for i, row in enumerate(rows, 1):
        try:
            fields = row['fields']
            day = datetime.strptime(fields['F'], '%Y/%m/%d').date()
            code = fields['G'].strip().lower()
            count = fields['H']
            if code not in allowed or type(count) is not int or not 0 <= count <= 2147483647:
                raise ValueError
            if result.setdefault((day, code), count) != count:
                raise ValueError
        except (ValueError, KeyError, AttributeError, TypeError):
            raise ValueError(f'第 {i} 行日期、渠道或人数无效，或同日同渠道数据冲突') from None
    return result


async def current_channels(db, user_id):
    from app.api.routes import read_qwen_config
    config, _ = await read_qwen_config(db, user_id)
    return channels(config)


async def save(db, user_id, rows, modified=None):
    values = normalize(rows, await current_channels(db, user_id))
    stmt = insert(Acquisition)
    stmt = stmt.on_conflict_do_update(
        index_elements=['user_id', 'day', 'code'],
        set_={'count': stmt.excluded.count, 'updated_at': stmt.excluded.updated_at},
        where=and_(Acquisition.updated_at < stmt.excluded.updated_at,
                   Acquisition.count != stmt.excluded.count) if modified else True)
    now = min(modified, utcnow()) if modified else utcnow()
    await db.execute(stmt, [dict(user_id=user_id, day=day, code=code, count=count, updated_at=now)
                            for (day, code), count in sorted(values.items())])
    await db.commit()
    return len(values)


async def report(db, user_id, days):
    active = await current_channels(db, user_id)
    today = datetime.now(timezone(timedelta(hours=8))).date()
    start = today - timedelta(days=days - 1)
    totals = dict.fromkeys(active, 0)
    rows = list(await db.scalars(select(Acquisition).where(
        Acquisition.user_id == user_id, Acquisition.day.between(start, today))))
    first = min((row.day for row in rows), default=today)
    daily = {first + timedelta(days=i): 0 for i in range((today - first).days + 1)}
    for row in rows:
        daily[row.day] += row.count
        totals[row.code] = totals.get(row.code, 0) + row.count
    return dict(active=active, totals=totals, daily=daily, total=sum(daily.values()))


def read_export(path):
    with path.open('rb') as stream:
        modified = datetime.fromtimestamp(os.fstat(stream.fileno()).st_mtime, timezone.utc)
        data = stream.read(10_000_001)
    if len(data) > 10_000_000:
        raise ValueError('文件过大')
    return json.loads(data), modified


async def watch_exports():
    while True:
        try:
            async with SessionLocal() as db:
                ids = (await db.scalars(select(User.id))).all()
            for user_id in ids:
                path = settings.acquisition_dir / f'{user_id}.json'
                try:
                    rows, modified = await asyncio.to_thread(read_export, path)
                    async with SessionLocal() as db:
                        await save(db, user_id, rows, modified)
                except FileNotFoundError:
                    continue
                except Exception:
                    runtime_logs.log_event(logging.ERROR, 'acquisition_import_failed', user_id=str(user_id))
        except Exception:
            runtime_logs.log_event(logging.ERROR, 'acquisition_scan_failed')
        await asyncio.sleep(3600)


SYNC_POLL_SECONDS = 60
_sync_attempts = {}


async def current_setup(db, user_id):
    from app.api.routes import read_qwen_config
    config, _ = await read_qwen_config(db, user_id)
    return channels(config), (config.get('wps_share_id') or '').strip()


async def sync(db, user_id):
    active, share_id = await current_setup(db, user_id)
    if not share_id:
        raise ValueError('请先在站点设置中填写快查表单')
    if not active:
        return 0
    rows = []
    async with WpsQueryClient(share_id) as client:
        for code in active:
            rows.extend(await client.query_value(code))
    if not rows:
        return 0
    return await save(db, user_id, rows)


async def sync_all():
    from app.api.routes import read_qwen_config
    async with SessionLocal() as db:
        user_ids = (await db.scalars(select(User.id).where(User.enabled.is_(True)))).all()
        targets = {}
        for user_id in user_ids:
            config, _ = await read_qwen_config(db, user_id)
            if not config.get('acquisition_auto_sync', True):
                _sync_attempts.pop(user_id, None)
                continue
            active, share_id = await current_setup(db, user_id)
            if share_id and active:
                signature = (share_id, tuple(sorted(active)), config.get('acquisition_sync_minutes', 360))
                previous = _sync_attempts.get(user_id)
                now = monotonic()
                if previous and previous[0] == signature and now - previous[1] < signature[2] * 60:
                    continue
                _sync_attempts[user_id] = (signature, now)
                targets[user_id] = (share_id, active)
    if not targets:
        return 0
    keys = sorted({(share_id, code) for share_id, active in targets.values() for code in active})
    rows_by_key = {}
    clients = {}
    try:
        for share_id, code in keys:
            if share_id not in clients:
                clients[share_id] = WpsQueryClient(share_id)
            try:
                rows_by_key[(share_id, code)] = await clients[share_id].query_value(code)
            except Exception:
                runtime_logs.log_event(logging.ERROR, 'acquisition_sync_failed')
    finally:
        for client in clients.values():
            await client.close()
    total = 0
    for user_id, (share_id, active) in targets.items():
        rows = [row for code in active for row in rows_by_key.get((share_id, code), [])]
        if not rows:
            continue
        try:
            async with SessionLocal() as db:
                total += await save(db, user_id, rows)
        except Exception:
            runtime_logs.log_event(logging.ERROR, 'acquisition_sync_failed', user_id=str(user_id))
    return total


async def sync_wps_loop():
    while True:
        try:
            await sync_all()
        except Exception:
            runtime_logs.log_event(logging.ERROR, 'acquisition_sync_failed')
        await asyncio.sleep(SYNC_POLL_SECONDS)
