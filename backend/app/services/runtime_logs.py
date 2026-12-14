import base64
import heapq
import json
import logging
import os
import re
import sys
import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

from app.config import BACKEND_DIR, settings


CAPACITY = 10000
SCAN_BYTES = 64 * 1024 * 1024
BODY_BYTES = 32 * 1024
DETAIL_CHARS = 48 * 1024
MAX_LINE_BYTES = 2 * 1024 * 1024
STARTED_AT = datetime.now(timezone.utc).isoformat()
request_id = ContextVar('runtime_log_request_id', default=None)
request_context = ContextVar('runtime_log_request_context', default=None)
detailed_logging = ContextVar('runtime_log_detailed_logging', default=None)
_lock = RLock()
_sequence = 0
_batch = None
_batch_pid = None
_storage_available = True
_BATCH_NAME = re.compile(r'runtime-\d{20}-\d+-[0-9a-f]{32}\.jsonl')
_EVENTS = {
    'startup': '服务启动完成',
    'startup_failed': '服务启动失败',
    'shutdown': '服务停止',
    'request_completed': '请求处理完成',
    'request_failed': '请求处理失败',
    'database_failed': '数据库请求失败',
    'integrity_failed': '数据约束冲突',
}


def _directory():
    directory = Path(settings.runtime_log_dir)
    return directory if directory.is_absolute() else BACKEND_DIR / directory


@contextmanager
def _disk_lock(directory):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (directory / '.runtime.lock').open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b'\0')
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == 'nt':
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def read_config():
    path = _directory() / 'runtime-config.json'
    try:
        config = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(config, dict) or type(config.get('detailed_logging')) is not bool:
            raise ValueError('Invalid runtime log configuration')
        return {'detailed_logging': config['detailed_logging']}
    except FileNotFoundError:
        return {'detailed_logging': True}


def save_config(enabled):
    directory = _directory()
    with _lock:
        with _disk_lock(directory):
            path = directory / f'.runtime-config-{uuid4().hex}.tmp'
            try:
                with path.open('x', encoding='utf-8') as handle:
                    json.dump({'detailed_logging': enabled}, handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(path, directory / 'runtime-config.json')
            finally:
                path.unlink(missing_ok=True)
    return {'detailed_logging': enabled}


def details_enabled():
    snapshot = detailed_logging.get()
    if snapshot is not None:
        return snapshot
    try:
        return read_config()['detailed_logging']
    except (OSError, ValueError):
        return False


def _batches(directory):
    batches = []
    for path in directory.iterdir():
        if not _BATCH_NAME.fullmatch(path.name) or path.is_symlink():
            continue
        try:
            if path.is_file():
                batches.append((path.stat().st_mtime_ns, path.name, path))
        except FileNotFoundError:
            continue
    return [item[2] for item in sorted(batches, reverse=True)]


def _log_files(directory):
    files = _batches(directory) if directory.exists() else []
    skill_directory = directory / 'skill错误访问'
    if skill_directory.is_dir() and not skill_directory.is_symlink():
        files.extend(_batches(skill_directory))
    return sorted(files, key=lambda path: path.name, reverse=True)


def clear_logs():
    global _batch, _batch_pid
    directory = _directory()
    with _lock:
        with _disk_lock(directory):
            batches = _batches(directory)
            for path in batches:
                path.unlink()
            skill_directory = directory / 'skill错误访问'
            if skill_directory.is_dir() and not skill_directory.is_symlink():
                with _disk_lock(skill_directory):
                    skill_batches = _batches(skill_directory)
                    for path in skill_batches:
                        path.unlink()
                    batches.extend(skill_batches)
            _category_batches.clear()
            _batch = None
            _batch_pid = None
    return len(batches)


_category_batches = {}


def _append(entry, directory=None):
    global _batch, _batch_pid
    directory = _directory() if directory is None else directory
    _batch, _batch_pid = _category_batches.get(directory, (None, None))
    payload = (json.dumps(entry, ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8')
    with _disk_lock(directory):
        if (_batch_pid != os.getpid() or _batch is None or not _batch.exists()
                or _batch.stat().st_size + len(payload) > settings.runtime_log_batch_bytes):
            stamp = datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')
            _batch = directory / f'runtime-{stamp}-{os.getpid()}-{uuid4().hex}.jsonl'
            _batch_pid = os.getpid()
            with _batch.open('xb'):
                pass
        _category_batches[directory] = (_batch, _batch_pid)
        if _batch.is_symlink():
            raise OSError('Invalid log batch')
        with _batch.open('ab') as handle:
            handle.write(payload)
        for path in _batches(directory)[settings.runtime_log_batches:]:
            path.unlink()


def skill_headers(headers):
    patterns = {
        'traceparent': r'00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}',
        'b3': r'(?:[0-9a-f]{16}|[0-9a-f]{32})-[0-9a-f]{16}(?:-[01d](?:-[0-9a-f]{16})?)?',
        'x-b3-traceid': r'(?:[0-9a-f]{16}|[0-9a-f]{32})',
        'x-b3-spanid': r'[0-9a-f]{16}',
        'sec-fetch-mode': r'(?:navigate|cors|no-cors|same-origin|websocket)',
        'sec-fetch-dest': r'(?:document|empty|iframe|script|fetch)',
    }
    result = {}
    for name, pattern in patterns.items():
        value = headers.get(name)
        if value is not None:
            value = value.strip().lower()
            result[name] = value if re.fullmatch(pattern, value) else '[INVALID]'
    result['accept_html'] = 'text/html' in headers.get('accept', '').lower()
    return result


def log_skill_failure(request, status, reason, correlation, exc=None):
    global _storage_available
    try:
        scope = request.scope
        path = scope.get('raw_path', scope['path'].encode('utf-8')).decode('latin-1')
        query = scope.get('query_string', b'').decode('latin-1')
        headers = [(key.decode('latin-1'), value.decode('latin-1')) for key, value in scope['headers']]
        transaction = {
            'method': request.method, 'path': path, 'query': query,
            'url': path + ('?' + query if query else ''), 'status': status,
            'detailed_logging': True, 'request_headers': json.dumps(headers, ensure_ascii=False),
        }
        if exc is not None:
            transaction['exception'] = ''.join(traceback.TracebackException.from_exception(exc, capture_locals=False).format())
        entry = {
            'id': f'{os.getpid()}-{uuid4().hex}',
            'time': datetime.now(timezone.utc).isoformat(),
            'level': 'ERROR' if status >= 500 or exc is not None else 'WARNING',
            'logger': 'app.runtime', 'message': 'Skill 错误访问',
            'details': f'reason={reason}', 'reason': reason, 'request_id': correlation,
            'client_ip': request.client.host if request.client else None, 'http': transaction,
        }
        with _lock:
            directory = _directory() / 'skill错误访问'
            if directory.is_symlink():
                raise OSError('Invalid skill log directory')
            _append(entry, directory)
            _storage_available = True
    except Exception:
        _storage_available = False


def redact_identity(text):
    text = re.sub(r'(?i)((?:https?|socks4a?|socks5h?)://)[^\s/@]+@', r'\1[REDACTED]@', text)
    return re.sub(r'(?i)([\"\'](?:toy_open_id|toyOpenId)[\"\']\s*:\s*)[\"\'](?:\\.|[^\"\'\\])*[\"\']', r'\1"[REDACTED]"', text)


def raw_text(value, limit=DETAIL_CHARS):
    text = redact_identity(value if isinstance(value, str) else str(value))
    marker = f'\n[TRUNCATED original_chars={len(text)} limit_chars={limit}]'
    return text if len(text) <= limit else text[:limit - len(marker)] + marker


def body_details(content, total=None, complete=True):
    total = len(content) if total is None else total
    prefix = bytes(content[:BODY_BYTES])
    try:
        text = prefix.decode('utf-8')
        encoding = 'utf-8'
    except UnicodeDecodeError:
        text = base64.b64encode(prefix).decode('ascii')
        encoding = 'base64'
    marker = ''
    if total > len(prefix) or not complete:
        marker = f'\n[TRUNCATED captured_bytes={len(prefix)} observed_bytes={total} limit_bytes={BODY_BYTES} complete={complete}]'
    return f'encoding={encoding} observed_bytes={total}\n{text}{marker}'


def body_data(content=b'', total=None, complete=True, note=None):
    total = len(content) if total is None else total
    prefix = bytes(content[:BODY_BYTES])
    try:
        text = prefix.decode('utf-8')
        encoding = 'utf-8'
    except UnicodeDecodeError:
        text = base64.b64encode(prefix).decode('ascii')
        encoding = 'base64'
    text = redact_identity(text)
    if re.search(r'(?i)toy_?open_?id', text) and (not complete or encoding != 'utf-8'):
        text = '[REDACTED incomplete identity body]'
    return {'text': text, 'encoding': encoding, 'observed_bytes': total,
            'captured_bytes': len(prefix), 'limit_bytes': BODY_BYTES,
            'complete': complete, 'truncated': total > len(prefix) and len(prefix) == BODY_BYTES, 'note': note}


def http_transaction(method, url, headers=(), body=None, detailed=None):
    detailed = details_enabled() if detailed is None else detailed
    transaction = {'method': method, 'url': str(url), 'detailed_logging': detailed}
    if detailed:
        transaction.update(request_headers=raw_text(json.dumps(list(headers), ensure_ascii=False)), request_body=body)
    return transaction


def log_http(transaction, started_at, exc=None, source='app.runtime'):
    from time import perf_counter
    transaction['duration_ms'] = round((perf_counter() - started_at) * 1000, 1)
    if exc is not None:
        transaction['exception'] = exception_details(exc, transaction.get('detailed_logging'))
    status = transaction.get('status')
    level = logging.ERROR if exc is not None or status is not None and status >= 500 else logging.WARNING if status is not None and status >= 400 else logging.INFO
    log_event(level, f"HTTP {transaction['method']} {transaction['url']}", source=source, http=transaction)


def exception_details(exc, detailed=None):
    context = request_context.get()
    if context and context[0].url.path.startswith('/api/system/proxies'):
        return f'{type(exc).__name__}: proxy request details omitted'
    if context and context[0].url.path.startswith('/api/public/videos/') and context[0].url.path.endswith('/claim'):
        return f'{type(exc).__name__}: identity-bearing request details omitted'
    if not (details_enabled() if detailed is None else detailed):
        return f'{type(exc).__name__}: exception details omitted'
    trace = traceback.TracebackException.from_exception(exc, capture_locals=False)
    return raw_text(''.join(trace.format()))


class BilibiliLogger:
    def info(self, template, *args):
        self._log(logging.INFO, template, args)

    def warning(self, template, *args):
        self._log(logging.WARNING, template, args)

    def debug(self, template, *args):
        self._log(logging.DEBUG, template, args)

    def error(self, template, *args):
        self._log(logging.ERROR, template, args)

    def exception(self, template, *args):
        self._log(logging.ERROR, template, args, sys.exc_info()[1])

    def _log(self, level, template, args, exc=None):
        message = template % args if args else template
        log_event(level, raw_text(message, 2048), exc, source='app.bilibili', original_message=message)


bilibili_logger = BilibiliLogger()


class RuntimeLogHandler(logging.Handler):
    def emit(self, record):
        global _sequence, _storage_available
        context = request_context.get()
        if context and context[0].url.path.rstrip('/') == '/api/system/runtime-logs':
            return
        event = getattr(record, 'runtime_event', None)
        message = _EVENTS.get(event, event) if event is not None else record.getMessage()
        exc = getattr(record, 'runtime_exception', None)
        details = []
        if context:
            request, started_at = context
            from time import perf_counter
            details.append(f'{request.method} {request.url}')
            details.append(f'duration_ms={round((perf_counter() - started_at) * 1000, 1)}')
        data = getattr(record, 'runtime_data', {})
        detailed = data.get('http', {}).get('detailed_logging')
        if detailed is None:
            detailed = details_enabled()
        for key, value in data.items():
            if key != 'http' and detailed:
                details.append(f'{key}={raw_text(value)}')
        if isinstance(exc, BaseException):
            details.append(exception_details(exc, detailed))
        elif record.exc_info:
            details.append(exception_details(record.exc_info[1], detailed))
        with _lock:
            _sequence += 1
            correlation = request_id.get()
            entry = {
                'id': f'{os.getpid()}-{uuid4().hex}-{_sequence}',
                'time': datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
                'level': record.levelname,
                'logger': getattr(record, 'runtime_source', 'app.runtime'),
                'message': raw_text(message, 2048),
                'details': raw_text('\n'.join(details)),
                'request_id': correlation if isinstance(correlation, str) and re.fullmatch(r'[0-9a-f-]{36}', correlation) else None,
            }
            if isinstance(data.get('http'), dict):
                entry['http'] = data['http']
            try:
                _append(entry)
                _storage_available = True
            except OSError:
                _storage_available = False


logger = logging.getLogger('app.runtime')
logger.setLevel(logging.DEBUG)
logger.propagate = False
if not any(isinstance(handler, RuntimeLogHandler) for handler in logger.handlers):
    logger.addHandler(RuntimeLogHandler())


def log_event(level, event, exc=None, source='app.runtime', **data):
    logger.log(level, '', extra={'runtime_event': event, 'runtime_exception': exc,
                               'runtime_source': source, 'runtime_data': data})


async def upstream_get(client, url, **kwargs):
    from time import perf_counter
    started_at = perf_counter()
    request = client.build_request('GET', url, **kwargs)
    detailed = details_enabled()
    transaction = http_transaction(request.method, request.url,
                                   [(k, v) for k, v in request.headers.multi_items() if k.lower() != "cookie"] if detailed else (),
                                   body_data(request.content) if detailed else None, detailed)
    exc = None
    try:
        response = await client.send(request, stream=True)
        transaction['status'] = response.status_code
        if detailed:
            transaction['response_headers'] = raw_text(json.dumps([(k, v) for k, v in response.headers.multi_items() if k.lower() != "set-cookie"], ensure_ascii=False))
        try:
            await response.aread()
            if detailed:
                transaction['response_body'] = body_data(response.content)
        finally:
            await response.aclose()
        return response
    except Exception as error:
        exc = error
        raise
    finally:
        log_http(transaction, started_at, exc, source='app.bilibili')


def _valid_entry(entry):
    return (isinstance(entry, dict)
            and all(isinstance(entry.get(key), str) and len(entry[key]) <= limit
                    for key, limit in [('id', 100), ('time', 40), ('level', 10), ('logger', 30), ('message', 2048)])
            and (entry.get('details') is None or isinstance(entry['details'], str) and len(entry['details']) <= DETAIL_CHARS)
            and (entry.get('http') is None or isinstance(entry['http'], dict)
                 and isinstance(entry['http'].get('method'), str)
                 and isinstance(entry['http'].get('url'), str)
                 and ('detailed_logging' not in entry['http'] or type(entry['http']['detailed_logging']) is bool)
                 and (entry['http'].get('request_headers') is None or isinstance(entry['http']['request_headers'], str))
                 and all(entry['http'].get(key) is None or isinstance(entry['http'][key], dict)
                         and isinstance(entry['http'][key].get('text'), str)
                         for key in ('request_body', 'response_body'))
                 and (entry['http'].get('response_headers') is None or isinstance(entry['http']['response_headers'], str))
                 and (entry['http'].get('exception') is None or isinstance(entry['http']['exception'], str)))
            and entry['level'] in {'DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'}
            and entry['logger'] in {'app.runtime', 'app.bilibili'}
            and (entry.get('request_id') is None or isinstance(entry['request_id'], str)
                 and re.fullmatch(r'[0-9a-f-]{36}', entry['request_id']) is not None))


def recent_logs(level=None, page=1, page_size=50):
    items = []
    scanned = retained = matched = 0
    truncated = False
    available = _storage_available
    files = []
    try:
        directory = _directory()
        files = _log_files(directory)
        for path in files:
            if scanned >= SCAN_BYTES:
                truncated = True
                break
            try:
                with path.open('rb') as handle:
                    remaining = min(os.fstat(handle.fileno()).st_size, SCAN_BYTES - scanned)
                    while remaining > 0:
                        line = handle.readline(min(MAX_LINE_BYTES + 1, remaining))
                        if not line:
                            break
                        remaining -= len(line)
                        scanned += len(line)
                        if len(line) > MAX_LINE_BYTES or not line.endswith(b'\n'):
                            truncated = True
                            break
                        try:
                            entry = json.loads(line)
                        except (ValueError, UnicodeError):
                            truncated = True
                            continue
                        if not _valid_entry(entry):
                            truncated = True
                            continue
                        retained += 1
                        if level is not None and entry['level'] != level:
                            continue
                        matched += 1
                        item = (entry['time'], entry['id'], matched, {key: entry.get(key) for key in
                                ('id', 'time', 'level', 'logger', 'message', 'request_id', 'details', 'http')})
                        if len(items) < CAPACITY:
                            heapq.heappush(items, item)
                        elif item[:3] > items[0][:3]:
                            heapq.heapreplace(items, item)
                    if handle.read(1):
                        truncated = True
            except FileNotFoundError:
                truncated = True
        total = len(items)
    except OSError:
        available = False
        total = len(items)
    truncated = truncated or matched > CAPACITY
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    offset = (page - 1) * page_size
    ordered = sorted(items, reverse=True)
    return {'items': [item[3] for item in ordered[offset:offset + page_size]],
            'total': total, 'page': page, 'page_size': page_size, 'capacity': CAPACITY,
            'retained': retained, 'started_at': STARTED_AT, 'process_id': os.getpid(),
            'scope': 'shared_directory', 'batch_bytes': settings.runtime_log_batch_bytes,
            'max_batches': settings.runtime_log_batches, 'batch_count': len(files),
            'body_bytes_limit': BODY_BYTES, 'details_chars_limit': DETAIL_CHARS,
            'scan_bytes_limit': SCAN_BYTES, 'truncated': truncated, 'storage_available': available}
