"""Shared transport: bounded retries, safe errors, pagination, metadata hooks.

No domains may use this transport for live writes until a reviewed adapter is
enabled. A limiter is injected so deployments can share state across workers.
"""
import asyncio
import random
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Awaitable, Callable, Protocol
import httpx


_response_pacing: ContextVar[dict | None] = ContextVar('marketplace_response_pacing', default=None)


@contextmanager
def capture_pacing():
    """Per-await context; concurrent sellers cannot exchange quota metadata."""
    budget = {}
    token = _response_pacing.set(budget)
    try:
        yield budget
    finally:
        _response_pacing.reset(token)


def safe_rate_headers(headers):
    # Only documented WB numeric quota fields. Never retain arbitrary headers.
    result = {}
    for key in ('Remaining', 'Retry', 'Reset', 'Limit'):
        value = headers.get('X-Ratelimit-'+key)
        if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 8:
            number = int(value)
            if 0 <= number <= 86400:
                result[key.lower()] = number
    return result


class ConnectorError(Exception):
    def __init__(self, code, status=None):
        self.code, self.status = code, status
        super().__init__(f'{code} (HTTP {status})' if status else code)


class AuthError(ConnectorError): pass
class RateLimitError(ConnectorError): pass
class NotFoundError(ConnectorError): pass
class ResponseError(ConnectorError): pass
class TransientError(ConnectorError): pass


class Limiter(Protocol):
    async def acquire(self, key: str) -> None: ...


class LocalLimiter:
    """Single-process development limiter; inject a shared limiter in production."""
    def __init__(self, interval=1.0):
        self.interval = interval
        self.next = {}
        self.lock = asyncio.Lock()

    async def acquire(self, key):
        async with self.lock:
            delay = max(0, self.next.get(key, 0) - time.monotonic())
            self.next[key] = time.monotonic() + delay + self.interval
        if delay: await asyncio.sleep(delay)


@dataclass(frozen=True)
class Method:
    code: str
    verb: str
    path: str
    group: str
    write: bool = False


def retry_delay(headers, attempt):
    value = headers.get('X-Ratelimit-Retry') or headers.get('Retry-After')
    if value:
        try: return min(60.0, max(0.0, float(value)))
        except ValueError:
            try: return min(60.0, max(0.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()))
            except (ValueError, TypeError): pass
    return min(30.0, 2 ** attempt + random.uniform(0, 1))


class SafeHTTPClient:
    def __init__(self, *, account_key, base_url, headers, limiter, metadata_hook, raw_hook=None, transport=None, attempts=4, sleeper=asyncio.sleep):
        if not base_url.startswith('https://'): raise ValueError('HTTPS required')
        self.account_key, self.limiter, self.metadata_hook, self.raw_hook = account_key, limiter, metadata_hook, raw_hook
        self.attempts, self.sleeper = attempts, sleeper
        self.client = httpx.AsyncClient(base_url=base_url.rstrip('/')+'/', headers=headers, timeout=httpx.Timeout(45, connect=5), follow_redirects=False, transport=transport)

    async def close(self): await self.client.aclose()

    async def request(self, method: Method, payload=None, *, params=None):
        if method.write: raise PermissionError('Live external writes are disabled')
        if '://' in method.path or method.path.startswith('//') or '?' in method.path: raise ValueError('Use a registered relative method path without secrets')
        for attempt in range(self.attempts):
            await self.limiter.acquire(self.account_key + ':' + method.group)
            started = time.monotonic()
            try:
                response = await self.client.request(method.verb, method.path.lstrip('/'), json=payload if method.verb == 'POST' else None, params=payload if method.verb == 'GET' else params)
                status = response.status_code
            except httpx.TransportError:
                await self.metadata_hook({'account': self.account_key, 'method': method.code, 'status': None, 'attempt': attempt + 1, 'duration_ms': round((time.monotonic() - started)*1000)})
                if attempt + 1 == self.attempts: raise TransientError('network_unavailable') from None
                await self.sleeper(retry_delay({}, attempt))
                continue
            quota = safe_rate_headers(response.headers) if method.code.startswith('wb.') else {}
            budget = _response_pacing.get()
            if budget is not None and 200 <= status < 300 and quota.get('remaining') == 0:
                budget['wait_seconds'] = max(budget.get('wait_seconds', 0), quota.get('reset', 0), quota.get('retry', 0))
            await self.metadata_hook({'account': self.account_key, 'method': method.code, 'status': status, 'attempt': attempt + 1, 'duration_ms': round((time.monotonic() - started)*1000), 'response_bytes': len(response.content)})
            if status in (401, 403): raise AuthError('authentication_or_scope_failed', status)
            if status == 404: raise NotFoundError('method_not_found_check_version', status)
            limited = status == 429 or status == 420 and method.code.startswith('ym.')
            if limited or status >= 500:
                if attempt + 1 == self.attempts:
                    error = RateLimitError if limited else TransientError
                    failure = error('retry_limit_exceeded', status)
                    if limited:
                        # Preserve the source's actual cooldown for consumers.
                        # retry_delay intentionally caps short transport sleeps;
                        # long report cooldowns must not be reduced to 60 s.
                        value = response.headers.get('X-Ratelimit-Retry') or response.headers.get('Retry-After')
                        try:
                            seconds = float(value)
                            failure.retry_after = max(1, min(86400, int(seconds)))
                        except (ValueError, TypeError, OverflowError):
                            failure.retry_after = 120 if method.code.startswith('ym.') else 60
                    raise failure
                await self.sleeper(retry_delay(response.headers, attempt))
                continue
            if not 200 <= status < 300: raise ResponseError('source_rejected_request', status)
            if status == 204 and method.code == 'wb.finance': return []
            try: data = response.json()
            except ValueError: raise ResponseError('source_response_is_not_json', status) from None
            if self.raw_hook: await self.raw_hook(method.code, data)
            return data

    async def pages(self, method, payload, advance, checkpoint, max_pages=10000):
        # Checkpoint belongs to the consumer's transaction with normalized rows.
        seen = set()
        for _ in range(max_pages):
            data = await self.request(method, payload)
            next_payload = advance(data, payload)
            yield data
            await checkpoint(next_payload)
            if next_payload is None: return
            marker = repr(next_payload)
            if marker in seen: raise ResponseError('pagination_cursor_did_not_advance')
            seen.add(marker)
            payload = next_payload
        raise ResponseError('pagination_limit_exceeded')
