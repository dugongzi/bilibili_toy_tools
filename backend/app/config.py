from pathlib import Path
from urllib.parse import quote_plus
import re

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / '.env', BACKEND_DIR / '.env'),
        env_file_encoding='utf-8', extra='ignore',
    )
    app_name: str = 'BilibiliToyTools'
    debug: bool = False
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
    allowed_origins: list[str] = ['http://localhost:5173', 'http://127.0.0.1:5173', 'http://localhost:8000', 'http://127.0.0.1:8000']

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
