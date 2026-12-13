from pathlib import Path
from typing import Literal
from urllib.parse import quote_plus
import re

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / '.env', BACKEND_DIR / '.env'),
        env_file_encoding='utf-8', extra='ignore', hide_input_in_errors=True,
    )
    app_name: str = 'BilibiliToyTools'
    debug: bool = False
    runtime_log_dir: str = 'logs/runtime'
    runtime_log_batch_bytes: int = Field(default=5 * 1024 * 1024, ge=64 * 1024, le=64 * 1024 * 1024)
    runtime_log_batches: int = Field(default=10, ge=2, le=100)
    app_env: Literal['production', 'local'] = 'production'
    local_resource_preview: bool = False
    qwen_office_download_url: str = ''
    skill_public_origin: str = ''
    skill_signing_secret: str = Field(default='', repr=False)
    analytics_secret: str = Field(default='', repr=False)
    skill_link_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    public_frontend_url: str = 'http://localhost:5174'

    @field_validator('public_frontend_url')
    @classmethod
    def validate_public_frontend_url(cls, value):
        from urllib.parse import urlsplit

        value = value.strip().rstrip('/')
        parsed = urlsplit(value)
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment or '\\' in value
                or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)):
            raise ValueError('PUBLIC_FRONTEND_URL 必须是 HTTP(S) 地址，不能带凭据、查询或片段')
        parsed.port
        if parsed.scheme != 'https' and parsed.hostname not in ('localhost', '127.0.0.1', '::1'):
            raise ValueError('PUBLIC_FRONTEND_URL 非本机地址必须使用 HTTPS')
        return value

    @field_validator('skill_public_origin')
    @classmethod
    def validate_skill_origin(cls, value):
        from urllib.parse import urlsplit

        value = value.strip().rstrip('/')
        if not value:
            return value
        parsed = urlsplit(value)
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.path or parsed.query or parsed.fragment
                or '\\' in value or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)):
            raise ValueError('SKILL_PUBLIC_ORIGIN 必须是 HTTP(S) 服务源地址，不能带路径或凭据')
        parsed.port
        return value
    postgres_user: str = 'btt'
    postgres_password: str = 'btt_pass'
    postgres_db: str = 'btt'
    db_host: str = 'db'
    db_port: int = 5432
    db_echo: bool = False
    admin_email: str = ''
    admin_password: str = Field(default='', min_length=0, max_length=1024)
    session_secure: bool = False
    session_days: int = Field(default=7, ge=1, le=30)
    allowed_origins: list[str] = ['http://localhost:5173', 'http://127.0.0.1:5173', 'http://localhost:5174', 'http://127.0.0.1:5174', 'http://localhost:8000', 'http://127.0.0.1:8000']

    @field_validator('admin_email')
    @classmethod
    def validate_admin_email(cls, value):
        normalized = value.strip().casefold()
        if normalized and (len(normalized) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', normalized)):
            raise ValueError('ADMIN_EMAIL 必须是有效邮箱地址')
        return normalized

    @property
    def database_url(self) -> str:
        return (
            f'postgresql+psycopg://{quote_plus(self.postgres_user)}'
            f':{quote_plus(self.postgres_password)}'
            f'@{self.db_host}:{self.db_port}/{quote_plus(self.postgres_db)}'
        )


settings = Settings()
