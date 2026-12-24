import asyncio
from contextlib import suppress
from app.services.acquisition import sync_wps_loop, watch_exports
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.routes import router
from app.api.growth_routes import router as growth_router
from app.auth import bootstrap_admin
from app.config import settings
from app.db import engine
from app.services import auto_sync, bili_service, proxy_pool, runtime_logs


def selector_loop_factory():
    return asyncio.SelectorEventLoop()


@asynccontextmanager
async def lifespan(app):
    try:
        await bootstrap_admin()
    except Exception as exc:
        runtime_logs.log_event(logging.ERROR, 'startup_failed', exc)
        raise
    proxy_pool.start()
    proxy_runtime = await proxy_pool.load_runtime_settings()
    bili_service.apply_concurrency(proxy_runtime)
    auto_sync.start()
    importer = asyncio.create_task(watch_exports()) if settings.acquisition_dir else None
    syncer = asyncio.create_task(sync_wps_loop())
    runtime_logs.log_event(logging.INFO, 'startup')
    try:
        yield
    finally:
        if importer:
            importer.cancel()
            with suppress(asyncio.CancelledError):
                await importer
        if syncer:
            syncer.cancel()
            with suppress(asyncio.CancelledError):
                await syncer
        await auto_sync.stop()
        await proxy_pool.stop()
        await bili_service.close_bili_client()
        await engine.dispose()
        runtime_logs.log_event(logging.INFO, 'shutdown')


class HTTPLogMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['path'].rstrip('/') == '/api/system/runtime-logs':
            return await self.app(scope, receive, send)
        request = Request(scope)
        started_at = perf_counter()
        skill_request = scope['path'].startswith('/s/')
        sensitive_request = (scope['path'].startswith('/api/system/proxies')
                             or scope['path'].startswith('/api/public/resource-phrases')
                             or scope['path'].endswith(('/resource-phrase', '/claim')))
        detailed = False if skill_request or sensitive_request else await run_in_threadpool(runtime_logs.details_enabled)
        detail_token = runtime_logs.detailed_logging.set(detailed)
        transaction = runtime_logs.http_transaction(
            request.method, '/s/[REDACTED]' if skill_request else request.url,
            [(key.decode('latin-1'), value.decode('latin-1')) for key, value in scope['headers']] if detailed else (),
            detailed=detailed)
        scope.setdefault('state', {})['runtime_http'] = transaction
        correlation = str(uuid4())
        scope['state']['request_id'] = correlation
        token = runtime_logs.request_id.set(correlation)
        context_token = runtime_logs.request_context.set((request, started_at))
        captured = bytearray()
        observed = 0
        complete = False
        response_captured = bytearray()
        response_observed = 0
        response_complete = False
        response_note = None
        streaming = False
        exc = None

        async def receive_logged():
            nonlocal observed, complete
            message = await receive()
            if detailed and message['type'] == 'http.request':
                chunk = message.get('body', b'')
                observed += len(chunk)
                captured.extend(chunk[:max(0, runtime_logs.BODY_BYTES - len(captured))])
                complete = not message.get('more_body', False)
            return message

        async def send_logged(message):
            nonlocal streaming, response_observed, response_complete, response_note
            if message['type'] == 'http.response.start':
                transaction['status'] = message['status']
            if not detailed:
                await send(message)
                return
            if message['type'] == 'http.response.start':
                headers = [(key.decode('latin-1'), value.decode('latin-1')) for key, value in message.get('headers', [])]
                streaming = any(key.lower() == 'content-type' and 'text/event-stream' in value.lower() for key, value in headers)
                transaction.update(status=message['status'], response_headers=runtime_logs.raw_text(json.dumps(headers, ensure_ascii=False)))
            elif message['type'] == 'http.response.body':
                streaming = streaming or message.get('more_body', False)
                if streaming:
                    response_note = '流式响应仅记录元数据，不采集正文。'
                    response_captured.clear()
                else:
                    chunk = message.get('body', b'')
                    response_observed += len(chunk)
                    response_captured.extend(chunk[:max(0, runtime_logs.BODY_BYTES - len(response_captured))])
                response_complete = not message.get('more_body', False)
            elif message['type'] == 'http.response.pathsend':
                response_note = '文件响应仅记录元数据，不会为日志打开文件。'
            await send(message)

        try:
            await self.app(scope, receive_logged, send_logged)
        except BaseException as error:
            exc = error
            raise
        finally:
            if detailed:
                content_lengths = request.headers.getlist('content-length')
                known_empty = (observed == 0 and bool(content_lengths)
                    and all(value.strip() == '0' for value in content_lengths)
                    and 'transfer-encoding' not in request.headers)
                sensitive_claim = request.url.path.startswith('/api/public/videos/') and request.url.path.endswith('/claim')
                transaction['request_body'] = runtime_logs.body_data(b'' if sensitive_claim else captured, observed, complete or known_empty,
                    '领取请求正文含身份字段，不采集。' if sensitive_claim else None if complete or known_empty else '仅采集应用实际读取的请求正文，不会为日志主动读取剩余正文。')
                transaction['response_body'] = runtime_logs.body_data(response_captured, response_observed,
                    response_complete and response_note is None, response_note)
            if skill_request:
                status = transaction.get('status', 500)
                reason = getattr(request.state, 'skill_failure', None)
                skill_exc = getattr(request.state, 'skill_error', None) or exc
                if skill_exc is not None:
                    category = 'database_failed' if isinstance(skill_exc, DBAPIError) else 'skill_processing_failed'
                    reason = f'{category}:{type(skill_exc).__name__}'
                elif status >= 400:
                    reason = reason or f'http_{status}'
                if reason:
                    try:
                        await run_in_threadpool(runtime_logs.log_skill_failure, request, status, reason, correlation, skill_exc)
                    except Exception:
                        pass
            else:
                runtime_logs.log_http(transaction, started_at, exc)
            runtime_logs.request_context.reset(context_token)
            runtime_logs.request_id.reset(token)
            runtime_logs.detailed_logging.reset(detail_token)


class LoggedFastAPI(FastAPI):
    def build_middleware_stack(self):
        return HTTPLogMiddleware(super().build_middleware_stack())


app = LoggedFastAPI(title=settings.app_name, debug=False, lifespan=lifespan)
app.include_router(growth_router)
app.include_router(router)


class AdminFiles(StaticFiles):
    async def get_response(self, path, scope):
        if path.split('/', 1)[0] in {'api', 's', 'health'}:
            raise HTTPException(404)
        if not Path(path).suffix and not path.startswith('assets/'):
            path = 'index.html'
        return await super().get_response(path, scope)


admin_dist = Path(__file__).resolve().parent.parent / 'admin_dist'
if admin_dist.is_dir():
    app.mount('/', AdminFiles(directory=admin_dist), name='admin')


def error(request, status, code, message):
    return JSONResponse(status_code=status, content={
        'code': code, 'message': message,
        'request_id': getattr(request.state, 'request_id', str(uuid4())),
    })


class RequestContextMiddleware:
    def __init__(self, app):
        self.app = app
        self.public_app = CORSMiddleware(
            app, allow_origins=['*'],
            allow_methods=['GET', 'POST'], allow_headers=['Content-Type', 'X-Requested-With'],
            allow_credentials=False,
        )

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        request = Request(scope)
        if not hasattr(request.state, 'request_id'):
            request.state.request_id = str(uuid4())

        async def send_headers(message):
            if message['type'] == 'http.response.start':
                from starlette.datastructures import MutableHeaders
                headers = MutableHeaders(scope=message)
                headers['X-Request-ID'] = request.state.request_id
                if request.url.path.startswith('/api/'):
                    headers['Cache-Control'] = 'no-store'
            await send(message)

        public = request.url.path.startswith('/api/public/')
        handler = self.public_app if public else self.app
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and request.url.path.startswith('/api/'):
            origin = request.headers.get('origin')
            public_post = public and request.method == 'POST'
            if not public_post and ((origin and origin not in settings.allowed_origins)
                                    or request.headers.get('sec-fetch-site') == 'cross-site'):
                return await error(request, 403, 'origin_forbidden', '请求来源未获允许')(scope, receive, send_headers)
            if request.headers.get('x-requested-with') != 'BilibiliToyTools':
                return await error(request, 403, 'csrf_rejected', '缺少请求校验头')(scope, receive, send_headers)
        await handler(scope, receive, send_headers)


app.add_middleware(RequestContextMiddleware)


def capture_exception(request, exc):
    if request.url.path.startswith('/s/'):
        request.state.skill_error = exc
        return
    transaction = getattr(request.state, 'runtime_http', None)
    if transaction is not None:
        sensitive_claim = request.url.path.startswith('/api/public/videos/') and request.url.path.endswith('/claim')
        transaction['exception'] = f'{type(exc).__name__}: identity-bearing request details omitted' if sensitive_claim else runtime_logs.exception_details(exc, transaction.get('detailed_logging'))


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    capture_exception(request, exc)
    codes = {401: 'unauthenticated', 403: 'forbidden', 404: 'not_found', 409: 'conflict', 422: 'invalid_input', 429: 'rate_limited', 501: 'not_implemented', 502: 'upstream_error', 504: 'upstream_timeout'}
    return error(request, exc.status_code, codes.get(exc.status_code, 'request_failed'), str(exc.detail))


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    capture_exception(request, exc)
    return error(request, 422, 'invalid_input', '请求参数无效，请核对字段格式、长度及必填项')


@app.exception_handler(IntegrityError)
async def integrity_error(request, exc):
    capture_exception(request, exc)
    return error(request, 409, 'conflict', '记录已存在或关联数据已发生变化，请刷新后重试')


@app.exception_handler(DBAPIError)
async def database_error(request, exc):
    capture_exception(request, exc)
    return error(request, 503, 'database_unavailable', '数据库暂不可用，请稍后重试')


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    capture_exception(request, exc)
    response = error(request, 500, 'internal_error', '服务暂时无法处理请求')
    response.headers['X-Request-ID'] = request.state.request_id
    response.headers['Cache-Control'] = 'no-store'
    return response
