import asyncio
import hashlib
import hmac
import logging
import os
import socket
import ssl
import traceback
import uuid
from datetime import timedelta
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit, urlunsplit

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import select, func, delete, case

from app.config import settings
from app.db import SessionLocal
from app.models import ProxyConfig, ProxyEndpoint, ProxySubscription, proxy_subscription_endpoints, utcnow

_TEST_URL = 'https://api.bilibili.com/x/web-interface/nav'
_worker = None
_logger = logging.getLogger('app.runtime')
_subscription_tasks = set()


class ProxyCandidates(list):
    def __init__(self, values=(), *, enabled=False):
        super().__init__(values)
        self.enabled = enabled


def key_path():
    return Path(settings.runtime_log_dir).resolve().parent / 'proxy-pool.key'


def cipher(create=False):
    path = key_path()
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(Fernet.generate_key())
        except FileExistsError:
            pass
    try:
        return Fernet(path.read_bytes())
    except (OSError, ValueError):
        raise HTTPException(503, '代理密钥不可用，请检查持久化目录及备份') from None


def parse_proxy(value):
    try:
        if not isinstance(value, str) or len(value) > 2048 or any(c.isspace() or ord(c) < 32 for c in value):
            raise ValueError()
        parts = urlsplit(value)
        if (parts.scheme.lower() != 'socks5' or not parts.hostname or not parts.port
                or parts.path not in ('', '/') or parts.query or parts.fragment
                or parts.netloc.count('@') > 1
                or (parts.username is None) != (parts.password is None)
                or parts.username == '' or parts.password == ''):
            raise ValueError()
        host = parts.hostname.lower()
        if len(host) > 253 or any(c in host for c in ('\\', '%', '@')):
            raise ValueError()
        if ':' in host:
            host = f'[{host}]'
        auth = parts.netloc.rsplit('@', 1)[0] + '@' if parts.username is not None else ''
        normalized = urlunsplit(('socks5', f'{auth}{host}:{parts.port}', '', '', ''))
        display = f'socks5://{host}:{parts.port}' + ('（已认证）' if auth else '')
        return normalized, display
    except (ValueError, UnicodeError):
        raise ValueError('格式无效，请填写 socks5://[用户名:密码@]主机:端口') from None


def reveal(row):
    try:
        return cipher().decrypt(row.encrypted_url.encode()).decode()
    except (InvalidToken, UnicodeError):
        raise HTTPException(503, '代理密钥与数据不匹配，请恢复密钥备份') from None


def fingerprint(value):
    return hmac.new(key_path().read_bytes(), value.encode(), hashlib.sha256).hexdigest()


async def lock(db):
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended('proxy-pool-config', 0))))


async def get_config(db):
    row = await db.get(ProxyConfig, 1)
    return row


def public_config(row):
    return {'enabled': row.enabled if row else False, 'scheduled': row.scheduled if row else False,
            'interval_minutes': row.interval_minutes if row else 60,
            'last_route': row.last_route if row else '', 'last_route_at': row.last_route_at if row else None}


async def record_route(route):
    try:
        async with SessionLocal() as db:
            config = await get_config(db)
            if config:
                config.last_route = route
                config.last_route_at = utcnow()
                await db.commit()
    except Exception:
        pass


def public_endpoint(row):
    return {'id': str(row.id), 'display': row.display, 'enabled': row.enabled, 'status': row.status,
            'latency_ms': row.latency_ms, 'checked_at': row.checked_at, 'error': row.error,
            'rank_latency_ms': row.rank_latency_ms, 'usage_count': row.usage_count,
            'consecutive_failures': row.consecutive_failures, 'last_request_ms': row.last_request_ms,
            'last_used_at': row.last_used_at}


def priority_order():
    score = func.coalesce(ProxyEndpoint.rank_latency_ms, ProxyEndpoint.latency_ms, 1500) + ProxyEndpoint.consecutive_failures * 2000
    available = case((ProxyEndpoint.enabled.is_(False), 1), (ProxyEndpoint.status == 'failed', 1), else_=0)
    return (available, score, ProxyEndpoint.last_used_at.asc().nulls_first(), ProxyEndpoint.id)


def apply_measurement(row, result):
    row.status, row.latency_ms, row.error = result
    row.checked_at = utcnow()
    if result[0] == 'ok' and result[1] is not None:
        row.rank_latency_ms = result[1] if row.rank_latency_ms is None else round(row.rank_latency_ms * .75 + result[1] * .25)
        row.consecutive_failures = 0


async def record_usage(identity, elapsed_ms, success):
    try:
        async with SessionLocal() as db:
            row = await db.scalar(select(ProxyEndpoint).where(ProxyEndpoint.id == uuid.UUID(str(identity))).with_for_update())
            if row is None:
                return
            row.last_used_at = utcnow()
            row.usage_count += 1
            elapsed_ms = max(1, min(round(elapsed_ms), 120000))
            row.last_request_ms = elapsed_ms
            if success:
                row.rank_latency_ms = elapsed_ms if row.rank_latency_ms is None else round(row.rank_latency_ms * .75 + elapsed_ms * .25)
                row.consecutive_failures = 0
            else:
                row.consecutive_failures = min(row.consecutive_failures + 1, 10)
            await db.commit()
    except Exception:
        _logger.warning('代理使用记录更新失败')


async def candidates():
    async with SessionLocal() as db:
        config = await get_config(db)
        if not config or not config.enabled:
            return ProxyCandidates()
        rows = list((await db.scalars(select(ProxyEndpoint).where(
            ProxyEndpoint.enabled.is_(True), ProxyEndpoint.status != 'failed').order_by(*priority_order()))).all())
        if not rows:
            return ProxyCandidates(enabled=True)
        return ProxyCandidates(((str(row.id), reveal(row)) for row in rows), enabled=True)


def measurement_error(exc):
    # Classify errors for a short explanation. The original traceback is returned separately.
    chain = []
    seen = set()
    while exc is not None and id(exc) not in seen:
        chain.append(exc)
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    if any(isinstance(item, httpx.ConnectTimeout) for item in chain):
        return '连接代理或建立代理通道超时，请检查地址、端口和网络'
    if any(isinstance(item, httpx.ReadTimeout) for item in chain):
        return '等待 B 站接口响应超时，请检查代理出口'
    if any(isinstance(item, httpx.WriteTimeout) for item in chain):
        return '向代理或 B 站发送请求超时'
    if any(isinstance(item, httpx.PoolTimeout) for item in chain):
        return '等待连接资源超时，请稍后重试'
    if any(isinstance(item, socket.gaierror) for item in chain):
        return '域名解析失败，请检查代理地址和服务器 DNS'
    if any(isinstance(item, ssl.SSLError) for item in chain):
        return 'TLS 安全连接失败，请检查代理出口和证书'
    if any(isinstance(item, ConnectionRefusedError) for item in chain):
        return '连接被拒绝，请检查代理地址、端口和服务状态'
    if any(isinstance(item, ConnectionResetError) for item in chain):
        return '连接被对端重置，请检查代理服务或出口网络'
    if any(type(item).__module__ == 'socksio.exceptions' and type(item).__name__ == 'ProtocolError' for item in chain):
        return 'SOCKS5 协议协商失败，代理返回的握手数据格式异常'
    if any(isinstance(item, httpx.ProxyError) for item in chain):
        messages = ' '.join(str(item).lower() for item in chain)
        if any(word in messages for word in ('authentication', 'unauthorized', 'username/password', 'username or password')):
            return '代理认证或认证方式协商失败，请检查账号密码及代理配置'
        return 'SOCKS5 代理协商失败，请检查协议、认证和代理服务状态'
    if any(isinstance(item, httpx.ConnectError) for item in chain):
        return '连接代理或建立代理通道失败，请检查地址、端口和网络'
    if any(isinstance(item, httpx.RemoteProtocolError) for item in chain):
        return '代理或目标服务器返回了无法识别的响应'
    if any(isinstance(item, httpx.TimeoutException) for item in chain):
        return '代理测速超时，请检查代理和出口网络'
    if any(isinstance(item, ImportError) and
           (getattr(item, 'name', None) == 'socksio' or 'socksio' in str(item).lower()) for item in chain):
        return '后端无法加载 SOCKS5 支持依赖 socksio，请检查运行环境'
    if any(isinstance(item, ImportError) for item in chain):
        return '后端依赖加载失败，请检查运行环境'
    return '测速发生未知错误，请检查代理配置和服务端运行环境'


_MEASURE_ATTEMPTS = 3
_MEASURE_ATTEMPT_SECONDS = 12


async def _measure_once(proxy_url):
    start = perf_counter()
    try:
        async with httpx.AsyncClient(proxy=proxy_url, timeout=10, trust_env=False) as client:
            response = await client.get(_TEST_URL, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.bilibili.com/'})
            if not response.is_success:
                status = response.status_code
                if status in (412, 429):
                    return ('failed', None, f'B 站接口返回 HTTP {status}，该代理出口可能受到请求限制'), False
                return ('failed', None, f'B 站接口返回 HTTP {status}，请检查代理出口和目标服务'), status == 408 or status >= 500
            try:
                payload = response.json()
            except ValueError:
                return ('failed', None, 'B 站接口返回非 JSON 内容，请检查代理出口'), True
            if (not isinstance(payload, dict) or type(payload.get('code')) is not int
                    or not -9999999999 <= payload['code'] <= 9999999999):
                return ('failed', None, 'B 站接口响应格式异常，请检查代理出口'), True
            if payload['code'] not in (0, -101):
                return ('failed', None, f'B 站接口返回业务错误码 {payload["code"]}，请检查代理出口'), False
        return ('ok', round((perf_counter() - start) * 1000), ''), False
    except Exception as exc:
        details = ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        return ('failed', None, f'{measurement_error(exc)}\n\n{details}'), not isinstance(exc, (ImportError, ValueError))


async def measure(proxy_url):
    failures = []
    for attempt in range(_MEASURE_ATTEMPTS):
        try:
            result, retryable = await asyncio.wait_for(_measure_once(proxy_url), timeout=_MEASURE_ATTEMPT_SECONDS)
        except asyncio.TimeoutError as exc:
            result = ('failed', None, '代理测速超时\n\n' + ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
            retryable = True
        if result[0] == 'ok':
            return result
        failures.append(f'第 {attempt + 1} 次：{result[2]}')
        if not retryable or attempt + 1 == _MEASURE_ATTEMPTS:
            break
        await asyncio.sleep(.2 * (attempt + 1))
    return 'failed', None, '\n\n'.join(failures)


async def measure_many(values):
    semaphore = asyncio.Semaphore(20)

    async def bounded(value):
        async with semaphore:
            return await measure(value)

    unique = list(dict.fromkeys(values))
    results = await asyncio.gather(*(bounded(value) for value in unique))
    return dict(zip(unique, results))


async def check_one(identity):
    async with SessionLocal() as db:
        row = await db.get(ProxyEndpoint, identity)
        if row is None:
            return None
        encrypted = row.encrypted_url
        try:
            url = reveal(row)
        except HTTPException:
            url = None
    result = await measure(url) if url else ('failed', None, '代理密钥不可用')
    async with SessionLocal() as db:
        await lock(db)
        row = await db.get(ProxyEndpoint, identity, with_for_update=True)
        if row is None or row.encrypted_url != encrypted:
            return None
        apply_measurement(row, result)
        await db.commit()
        return public_endpoint(row)


def parse_subscription_url(value):
    try:
        if not isinstance(value, str) or len(value) > 4096 or any(c.isspace() or ord(c) < 32 for c in value):
            raise ValueError()
        parts = urlsplit(value)
        if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username is not None or parts.fragment:
            raise ValueError()
        port = parts.port if parts.port is not None else (443 if parts.scheme == 'https' else 80)
        host = parts.hostname.encode('idna').decode('ascii').lower()
        if len(host) > 253 or '%' in host or '\\' in host or not 1 <= port <= 65535:
            raise ValueError()
        authority = f'[{host}]' if ':' in host else host
        if port != (443 if parts.scheme == 'https' else 80):
            authority += f':{port}'
        return parts, host, port, f'{parts.scheme}://{authority}'
    except (ValueError, UnicodeError):
        raise ValueError('订阅地址无效，请填写不含用户认证信息的 HTTP 或 HTTPS 地址') from None


def public_subscription(row):
    return {'id': str(row.id), 'display': row.display, 'enabled': row.enabled,
            'interval_minutes': row.interval_minutes, 'last_update': row.last_update,
            'last_result': row.last_result, 'next_update': row.next_update,
            'lease_until': row.lease_until, 'progress_total': row.progress_total,
            'progress_done': row.progress_done, 'progress_failed': row.progress_failed}


class SubscriptionFetchError(ValueError):
    """An explicitly sanitized error safe to display to an administrator."""


async def fetch_subscription(url):
    # Keep the subscription hostname for TLS verification and the HTTP Host header.
    parts, host, port, authority = parse_subscription_url(url)
    async with asyncio.timeout(25):
        addresses = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        ips = list(dict.fromkeys(item[4][0] for item in addresses))
        if not ips:
            raise SubscriptionFetchError('订阅域名没有可用的解析结果，请检查 DNS')
        context = ssl.create_default_context() if parts.scheme == 'https' else None
        reader = writer = None
        connection_errors = []
        for ip in ips:
            try:
                reader, writer = await asyncio.wait_for(asyncio.open_connection(ip, port, ssl=context,
                    server_hostname=host if context else None, limit=65536), timeout=5)
                break
            except (OSError, asyncio.TimeoutError) as exc:
                connection_errors.append(exc)
                continue
        if writer is None:
            if any(isinstance(exc, ssl.SSLError) for exc in connection_errors):
                raise SubscriptionFetchError('订阅服务器 TLS 安全连接失败，请检查证书和网络')
            if any(isinstance(exc, asyncio.TimeoutError) for exc in connection_errors):
                raise SubscriptionFetchError('连接订阅服务器超时，请检查服务器到订阅站点的网络')
            raise SubscriptionFetchError('无法连接订阅服务器，请检查服务器网络及订阅站点端口')
        try:
            target = (parts.path or '/') + (('?' + parts.query) if parts.query else '')
            if not target.isascii():
                raise SubscriptionFetchError('订阅地址中的路径和参数需进行 URL 编码')
            host_header = authority.split('://', 1)[1]
            writer.write(f'GET {target} HTTP/1.1\r\nHost: {host_header}\r\nUser-Agent: BilibiliToyTools/1.0\r\nAccept: text/plain, */*\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n'.encode('ascii'))
            await writer.drain()
            status = await reader.readline()
            fields = status.split()
            if len(status) > 8192 or len(fields) < 2 or len(fields[1]) != 3 or not fields[1].isdigit():
                raise SubscriptionFetchError('订阅服务器返回的 HTTP 响应无效')
            status_code = int(fields[1])
            if status_code != 200:
                if 300 <= status_code < 400:
                    raise SubscriptionFetchError(f'订阅服务器返回 HTTP {status_code} 跳转，当前不支持跳转')
                raise SubscriptionFetchError(f'订阅服务器返回 HTTP {status_code}，请检查链接和服务状态')
            headers = {}
            header_size = 0
            while True:
                line = await reader.readline()
                header_size += len(line)
                if header_size > 32768 or not line:
                    raise SubscriptionFetchError('订阅响应头无效')
                if line in (b'\r\n', b'\n'):
                    break
                name, sep, value = line.partition(b':')
                if not sep:
                    raise SubscriptionFetchError('订阅响应头无效')
                headers[name.strip().lower()] = value.strip().lower()
            if headers.get(b'content-encoding', b'identity') != b'identity':
                raise SubscriptionFetchError('订阅响应使用了不支持的压缩格式')
            maximum = 1024 * 1024
            body = bytearray()
            if headers.get(b'transfer-encoding') == b'chunked':
                while True:
                    line = await reader.readline()
                    try:
                        size = int(line.split(b';', 1)[0].strip(), 16)
                    except ValueError:
                        raise SubscriptionFetchError('订阅响应分块格式无效') from None
                    if size < 0 or len(body) + size > maximum:
                        raise SubscriptionFetchError('订阅内容超过 1 MiB')
                    if not size:
                        break
                    body.extend(await reader.readexactly(size))
                    if await reader.readexactly(2) != b'\r\n':
                        raise SubscriptionFetchError('订阅响应分块格式无效')
            elif b'transfer-encoding' in headers:
                raise SubscriptionFetchError('订阅响应传输编码不受支持')
            elif b'content-length' in headers:
                try:
                    size = int(headers[b'content-length'])
                except ValueError:
                    raise SubscriptionFetchError('订阅响应长度无效') from None
                if size < 0 or size > maximum:
                    raise SubscriptionFetchError('订阅内容超过 1 MiB 或响应长度无效')
                body.extend(await reader.readexactly(size))
            else:
                while True:
                    chunk = await reader.read(min(65536, maximum + 1 - len(body)))
                    if not chunk:
                        break
                    body.extend(chunk)
                    if len(body) > maximum:
                        raise SubscriptionFetchError('订阅内容超过 1 MiB')
            try:
                text = body.decode('utf-8-sig')
            except UnicodeDecodeError:
                raise SubscriptionFetchError('订阅内容不是 UTF-8 文本') from None
            lines = [(index, line.strip()) for index, line in enumerate(text.splitlines(), 1) if line.strip()]
            if not lines or len(lines) > 1000:
                raise SubscriptionFetchError('订阅为空或超过 1000 条，已保留原有代理')
            values = {}
            for index, line in lines:
                try:
                    value, display = parse_proxy(line)
                except ValueError:
                    raise SubscriptionFetchError(f'订阅第 {index} 行不是有效的 SOCKS5 地址，已保留原有代理') from None
                values[value] = display
            return values
        finally:
            writer.close()
            await writer.wait_closed()


async def cleanup_orphans(db):
    associated = select(proxy_subscription_endpoints.c.endpoint_id)
    ids = list((await db.scalars(select(ProxyEndpoint.id).where(
        ProxyEndpoint.manual.is_(False), ~ProxyEndpoint.id.in_(associated)))).all())
    if ids:
        await db.execute(delete(ProxyEndpoint).where(ProxyEndpoint.id.in_(ids)))
    return ids


async def refresh_subscription(identity, *, scheduled=False, progress=None):
    def emit(event):
        if progress:
            progress(event)

    lease = uuid.uuid4()
    async with SessionLocal() as db:
        await lock(db)
        row = await db.get(ProxySubscription, identity)
        now = utcnow()
        if not row:
            return None
        if row.lease_until and row.lease_until > now:
            return {'ok': False, 'message': '订阅正在更新'}
        if scheduled and (not row.enabled or (row.next_update and row.next_update > now)):
            return {'ok': False, 'message': '无需更新'}
        row.lease_id, row.lease_until = lease, now + timedelta(minutes=15)
        row.next_update = now + timedelta(minutes=row.interval_minutes)
        row.progress_total = row.progress_done = row.progress_failed = 0
        encrypted = row.encrypted_url
        await db.commit()
    emit({'stage': 'fetch', 'message': '正在获取订阅'})
    endpoint_ids = set()
    failed = 0
    done = 0
    tasks = []
    try:
        url = cipher().decrypt(encrypted.encode()).decode()
        values = await fetch_subscription(url)
        total = len(values)
        async with SessionLocal() as db:
            await lock(db)
            subscription = await db.get(ProxySubscription, identity)
            if not subscription or subscription.lease_id != lease:
                return {'ok': False, 'message': '订阅已更改或删除'}
            subscription.progress_total = total
            await db.commit()
        emit({'stage': 'testing', 'done': 0, 'total': total, 'failed': 0})
        semaphore = asyncio.Semaphore(20)

        async def probe(value):
            async with semaphore:
                return value, await measure(value)

        tasks = [asyncio.create_task(probe(value)) for value in values]
        for task in asyncio.as_completed(tasks):
            value, measurement = await task
            display = values[value]
            async with SessionLocal() as db:
                await lock(db)
                subscription = await db.get(ProxySubscription, identity)
                if not subscription or subscription.lease_id != lease:
                    return {'ok': False, 'message': '订阅已更改或删除'}
                endpoint = await db.scalar(select(ProxyEndpoint).where(ProxyEndpoint.fingerprint == fingerprint(value)).with_for_update())
                if endpoint is None and measurement[0] == 'ok':
                    endpoint = ProxyEndpoint(fingerprint=fingerprint(value),
                        encrypted_url=cipher().encrypt(value.encode()).decode(), display=display,
                        manual=False, enabled=True, status='unknown', error='')
                    db.add(endpoint)
                    await db.flush()
                if endpoint is not None:
                    apply_measurement(endpoint, measurement)
                    endpoint_ids.add(endpoint.id)
                    link = await db.scalar(select(proxy_subscription_endpoints.c.endpoint_id).where(
                        proxy_subscription_endpoints.c.subscription_id == identity,
                        proxy_subscription_endpoints.c.endpoint_id == endpoint.id))
                    if link is None:
                        await db.execute(proxy_subscription_endpoints.insert().values(
                            subscription_id=identity, endpoint_id=endpoint.id))
                if measurement[0] != 'ok':
                    failed += 1
                done += 1
                subscription.progress_done = done
                subscription.progress_failed = failed
                subscription.lease_until = utcnow() + timedelta(minutes=15)
                await db.commit()
            emit({'stage': 'testing', 'done': done, 'total': total, 'failed': failed,
                  'display': display, 'status': measurement[0], 'latency_ms': measurement[1],
                  'message': measurement[2]})
        error = ''
    except SubscriptionFetchError as exc:
        values = None
        error = f'更新失败，{exc}'
    except socket.gaierror:
        values = None
        error = '更新失败，订阅域名解析失败，请检查服务器 DNS 和网络'
    except TimeoutError:
        values = None
        error = '更新失败，获取订阅超时，请检查服务器到订阅站点的网络'
    except asyncio.IncompleteReadError:
        values = None
        error = '更新失败，订阅响应不完整，请检查订阅站点和网络'
    except (InvalidToken, UnicodeDecodeError, HTTPException):
        values = None
        error = '更新失败，无法解密订阅地址，请检查代理密钥'
    except OSError:
        values = None
        error = '更新失败，订阅连接中断，请检查服务器网络'
    except asyncio.CancelledError:
        try:
            async with SessionLocal() as db:
                await lock(db)
                subscription = await db.get(ProxySubscription, identity)
                if subscription and subscription.lease_id == lease:
                    subscription.lease_id = subscription.lease_until = None
                    subscription.last_update = utcnow()
                    subscription.last_result = f'更新中断，已完成 {done} 条'
                    subscription.next_update = None
                    await db.commit()
        except Exception:
            _logger.warning('代理订阅中断状态更新失败')
        raise
    except Exception:
        values = None
        error = '更新失败，订阅处理异常，请检查后端运行环境'
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    removed = []
    async with SessionLocal() as db:
        await lock(db)
        row = await db.get(ProxySubscription, identity)
        if not row or row.lease_id != lease:
            return {'ok': False, 'message': '订阅已更改或删除'}
        if values is not None:
            await db.execute(delete(proxy_subscription_endpoints).where(
                proxy_subscription_endpoints.c.subscription_id == identity,
                proxy_subscription_endpoints.c.endpoint_id.not_in(endpoint_ids)))
            removed = await cleanup_orphans(db)
            row.last_result = f'更新成功，共 {len(endpoint_ids)} 条代理，{failed} 条未通过测速'
        else:
            row.last_result = error + (f'，已完成 {done} 条' if done else '')
        row.last_update = utcnow()
        row.lease_id = row.lease_until = None
        result = row.last_result
        await db.commit()
    if removed:
        from app.services import bili_service
        for endpoint_id in removed:
            await bili_service.invalidate_proxy_client(str(endpoint_id))
    return {'ok': values is not None, 'message': result}


def start_subscription_refresh(identity, progress):
    async def run():
        try:
            result = await refresh_subscription(identity, progress=progress)
            progress({'stage': 'complete', **(result or {'ok': False, 'message': '订阅不存在'})})
        except asyncio.CancelledError:
            raise
        except Exception:
            _logger.warning('代理订阅更新失败')
            progress({'stage': 'complete', 'ok': False, 'message': '订阅更新失败，请检查后端运行环境'})
    task = asyncio.create_task(run())
    _subscription_tasks.add(task)
    task.add_done_callback(_subscription_tasks.discard)
    return task


async def refresh_due_subscriptions():
    async with SessionLocal() as db:
        ids = list((await db.scalars(select(ProxySubscription.id).where(
            ProxySubscription.enabled.is_(True),
            (ProxySubscription.next_update.is_(None)) | (ProxySubscription.next_update <= utcnow())))).all())
    semaphore = asyncio.Semaphore(3)
    async def bounded(identity):
        async with semaphore:
            await refresh_subscription(identity, scheduled=True)
    await asyncio.gather(*(bounded(identity) for identity in ids), return_exceptions=True)


async def schedule_loop():
    while True:
        try:
            async with SessionLocal() as db:
                await lock(db)
                config = await get_config(db)
                now = utcnow()
                due = bool(config and config.scheduled and (not config.next_check or config.next_check <= now))
                recovery_due = bool(config and config.enabled and (not config.next_recovery or config.next_recovery <= now))
                ids = []
                if due:
                    ids = list((await db.scalars(select(ProxyEndpoint.id).where(ProxyEndpoint.enabled.is_(True)))).all())
                    config.next_check = now + timedelta(minutes=config.interval_minutes)
                if recovery_due:
                    config.next_recovery = now + timedelta(minutes=5)
                    if not due:
                        ids = list((await db.scalars(select(ProxyEndpoint.id).where(
                            ProxyEndpoint.enabled.is_(True), ProxyEndpoint.status == 'failed',
                            (ProxyEndpoint.checked_at.is_(None)) | (ProxyEndpoint.checked_at <= now - timedelta(minutes=5)))
                            .order_by(ProxyEndpoint.checked_at.asc().nulls_first()).limit(30))).all())
                if due or recovery_due:
                    await db.commit()
                else:
                    await db.rollback()
            semaphore = asyncio.Semaphore(5)
            async def bounded(identity):
                async with semaphore:
                    await check_one(identity)
            await asyncio.gather(*(bounded(identity) for identity in ids), return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            _logger.warning('代理定期测速调度失败，将在下次检查时重试')
        await asyncio.sleep(30)


async def subscription_loop():
    while True:
        try:
            await refresh_due_subscriptions()
        except asyncio.CancelledError:
            raise
        except Exception:
            _logger.warning('代理订阅调度失败，将在下次检查时重试')
        await asyncio.sleep(30)


async def run_workers():
    await asyncio.gather(schedule_loop(), subscription_loop())


def start():
    global _worker
    _worker = asyncio.create_task(run_workers())


async def stop():
    global _worker
    if _worker:
        _worker.cancel()
        try:
            await _worker
        except asyncio.CancelledError:
            pass
        _worker = None
    tasks = list(_subscription_tasks)
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
