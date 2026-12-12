from pathlib import Path
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict

# 根据文件位置定位，不依赖当前工作目录
BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """应用配置：唯一入口。

    .env 只有一份，位于项目根目录；backend/.env 若存在则用于本地覆盖（优先级更高）。
    """

    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "BilibiliToyTools"
    debug: bool = False

    bili_cookie: str = ""

    # PostgreSQL
    postgres_user: str = "btt"
    postgres_password: str = "btt_pass"
    postgres_db: str = "btt"
    db_host: str = "db"
    db_port: int = 5432
    db_echo: bool = False

    @property
    def database_url(self) -> str:
        """SQLAlchemy 异步连接串（psycopg3 驱动）。"""
        return (
            f"postgresql+psycopg://{quote_plus(self.postgres_user)}"
            f":{quote_plus(self.postgres_password)}"
            f"@{self.db_host}:{self.db_port}/{self.postgres_db}"
        )


settings = Settings()
