import hashlib
import hmac
import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.db import get_session
from app.models import Session, User, utcnow

DB = Annotated[AsyncSession, Depends(get_session)]
COOKIE = 'btt_session'


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=64)
    return f'scrypt${salt.hex()}${key.hex()}'


def check_password(password: str, encoded: str) -> bool:
    try:
        kind, salt, expected = encoded.split('$')
        if kind != 'scrypt':
            return False
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1, dklen=64)
        return hmac.compare_digest(actual.hex(), expected)
    except (ValueError, TypeError):
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def current_user(request: Request, db: DB) -> User:
    token = request.cookies.get(COOKIE, '')
    user = await db.scalar(select(User).join(Session, Session.user_id == User.id).where(
        Session.token_hash == token_hash(token), Session.revoked_at.is_(None),
        Session.expires_at > utcnow(), User.enabled.is_(True),
    ))
    if user is None:
        raise HTTPException(401, '请登录后继续')
    return user


async def administrator(actor: User = Depends(current_user)) -> User:
    if not actor.is_admin:
        raise HTTPException(403, '需要管理员权限')
    return actor


Actor = Annotated[User, Depends(current_user)]
Admin = Annotated[User, Depends(administrator)]


async def bootstrap_admin():
    if not settings.admin_email:
        raise RuntimeError('必须配置有效的 ADMIN_EMAIL')
    if not settings.admin_password:
        raise RuntimeError('必须配置 ADMIN_PASSWORD')
    email = settings.admin_email
    from app.db import SessionLocal
    from sqlalchemy.dialects.postgresql import insert
    async with SessionLocal() as db:
        existing = await db.scalar(select(User).where(User.email == email).with_for_update())
        if existing:
            existing.is_admin = True
            await db.commit()
            return
        encoded = await run_in_threadpool(hash_password, settings.admin_password)
        await db.execute(insert(User).values(name='管理员', email=email, password_hash=encoded, enabled=True, is_admin=True).on_conflict_do_nothing(index_elements=['email']))
        await db.commit()
