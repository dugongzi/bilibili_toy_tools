import secrets

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import ResourceEntry


def entry_url(toy_url, code):
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(toy_url)
    query = f'{parts.query}&' if parts.query else ''
    return urlunsplit(parts._replace(path=parts.path or '/', query=f'{query}entry={code}'))


async def create_entry(video, db):
    video_id = video.id
    entry = await db.scalar(select(ResourceEntry).where(ResourceEntry.video_id == video_id))
    if entry is not None:
        return entry.code

    entry = ResourceEntry(code=secrets.token_urlsafe(12), video_id=video_id)
    db.add(entry)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        entry = await db.scalar(select(ResourceEntry).where(ResourceEntry.video_id == video.id))
        if entry is not None:
            return entry.code
        raise
    return entry.code


async def parse_entry(code, db):
    return await db.scalar(select(ResourceEntry).where(ResourceEntry.code == code))
