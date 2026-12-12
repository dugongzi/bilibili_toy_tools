import asyncio
import sys

from fastapi import FastAPI

from app.api.routes import router
from app.config import settings

# psycopg 异步不支持 Windows 默认的 ProactorEventLoop
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

app = FastAPI(title=settings.app_name, debug=settings.debug)
app.include_router(router)
