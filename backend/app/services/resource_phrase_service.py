import os
from pathlib import Path
import re
import secrets
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import select

from app.config import BACKEND_DIR, settings
from app.models import ResourcePhrase


PATTERN = re.compile(r'(?<![A-Za-z0-9_-])BTT-([A-Za-z0-9_-]{24})(?![A-Za-z0-9_-])')


def cipher(create=False):
    try:
        if settings.resource_link_key:
            return Fernet(settings.resource_link_key.encode('ascii'))
        directory = Path(settings.runtime_log_dir)
        if not directory.is_absolute():
            directory = BACKEND_DIR / directory
        path = directory.resolve().parent / 'resource-links.key'
        if create:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, 'wb') as stream:
                    stream.write(Fernet.generate_key())
            except FileExistsError:
                pass
        return Fernet(path.read_bytes())
    except (OSError, ValueError, UnicodeError):
        raise HTTPException(503, '资源口令密钥不可用，请检查 RESOURCE_LINK_KEY 或持久化密钥文件') from None


def extract_code(text):
    codes = PATTERN.findall(text)
    if len(codes) != 1:
        raise HTTPException(422, '请粘贴一条完整的资源口令文案')
    return codes[0]


def validate_url(value):
    try:
        parts = urlsplit(value)
        if (parts.scheme not in ('http', 'https') or not parts.hostname
                or parts.username is not None or parts.password is not None
                or '\\' in value or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)):
            raise ValueError()
        parts.port
    except ValueError:
        raise HTTPException(422, '资源目标地址无效，请联系作者更新入口') from None
    return value


async def create_phrase(video, url, db):
    validate_url(url)
    # The owning video is locked by the route so repeated requests share one phrase.
    row = await db.scalar(select(ResourcePhrase).where(ResourcePhrase.video_id == video.id))
    existing = row or await db.scalar(select(ResourcePhrase).limit(1))
    encryptor = cipher(create=existing is None)
    if row is None:
        row = ResourcePhrase(code=secrets.token_urlsafe(18), video_id=video.id)
        db.add(row)
    row.encrypted_url = encryptor.encrypt(url.encode()).decode('ascii')
    return f'【复制此完整内容到简介中粘贴自动获取 BTT-{row.code}】'


UNLOCK_TTL = 900


def issue_unlock(video_id):
    return cipher().encrypt(f'resource-unlock:{video_id}'.encode()).decode('ascii')


def require_unlock(video_id, token):
    if token:
        try:
            if cipher().decrypt(token.encode('ascii'), ttl=UNLOCK_TTL) == f'resource-unlock:{video_id}'.encode():
                return
        except (InvalidToken, UnicodeError):
            pass
    raise HTTPException(403, '请重新输入当前视频的口令')


def reveal(row):
    try:
        return validate_url(cipher().decrypt(row.encrypted_url.encode('ascii')).decode('utf-8'))
    except (InvalidToken, UnicodeError):
        raise HTTPException(503, '资源口令暂时无法解析，请联系管理员检查密钥') from None
