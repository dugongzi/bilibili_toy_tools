import asyncio
import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from app.api.routes import router
from app.auth import bootstrap_admin
from app.config import settings
from app.db import engine
from app.services.skill_service import SkillAccessLogFilter

logging.getLogger('uvicorn.access').addFilter(SkillAccessLogFilter())


def selector_loop_factory():
    return asyncio.SelectorEventLoop()


@asynccontextmanager
async def lifespan(app):
    await bootstrap_admin()
    yield
    await engine.dispose()


app = FastAPI(title=settings.app_name, debug=False, lifespan=lifespan)
app.include_router(router)


def error(request, status, code, message):
    return JSONResponse(status_code=status, content={
        'code': code, 'message': message,
        'request_id': getattr(request.state, 'request_id', str(uuid4())),
    })


@app.middleware('http')
async def request_context(request: Request, call_next):
    request.state.request_id = str(uuid4())
    if request.method not in ('GET', 'HEAD', 'OPTIONS') and request.url.path.startswith('/api/'):
        origin = request.headers.get('origin')
        if (origin and origin not in settings.allowed_origins) or request.headers.get('sec-fetch-site') == 'cross-site':
            return error(request, 403, 'origin_forbidden', '请求来源未获允许')
        if request.headers.get('x-requested-with') != 'BilibiliToyTools':
            return error(request, 403, 'csrf_rejected', '缺少请求校验头')
    response = await call_next(request)
    response.headers['X-Request-ID'] = request.state.request_id
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    codes = {401: 'unauthenticated', 403: 'forbidden', 404: 'not_found', 409: 'conflict', 422: 'invalid_input', 429: 'rate_limited', 501: 'not_implemented', 502: 'upstream_error', 504: 'upstream_timeout'}
    return error(request, exc.status_code, codes.get(exc.status_code, 'request_failed'), str(exc.detail))


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return error(request, 422, 'invalid_input', '请求参数无效，请核对字段格式、长度及必填项')


@app.exception_handler(IntegrityError)
async def integrity_error(request, exc):
    return error(request, 409, 'conflict', '记录已存在或关联数据已发生变化，请刷新后重试')


@app.exception_handler(DBAPIError)
async def database_error(request, exc):
    return error(request, 503, 'database_unavailable', '数据库暂不可用，请稍后重试')


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    return error(request, 500, 'internal_error', '服务暂时无法处理请求')
