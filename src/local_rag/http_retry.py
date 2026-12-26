"""Pooled HTTP helpers with bounded exponential-backoff retry for transient errors."""

from __future__ import annotations

import asyncio
import atexit
import datetime as dt
import email.utils
import threading
import time
import weakref
from typing import Any

import httpx

TRANSIENT_STATUS_CODES = frozenset({429, 502, 503, 504})
_MAX_RETRY_AFTER_SECONDS = 60.0
_REAL_SYNC_CLIENT = httpx.Client
_REAL_ASYNC_CLIENT = httpx.AsyncClient
_POOL_LIMITS = httpx.Limits(max_connections=32, max_keepalive_connections=16)

_sync_clients: dict[float, httpx.Client] = {}
_sync_lock = threading.Lock()
_async_clients: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[float, httpx.AsyncClient]] = (
    weakref.WeakKeyDictionary()
)


def _pooled_sync_client(timeout: float) -> httpx.Client:
    key = float(timeout)
    with _sync_lock:
        client = _sync_clients.get(key)
        if client is not None and not client.is_closed:
            return client
        client = _REAL_SYNC_CLIENT(timeout=key, limits=_POOL_LIMITS)
        _sync_clients[key] = client
        return client


def _pooled_async_client(timeout: float) -> httpx.AsyncClient:
    loop = asyncio.get_running_loop()
    key = float(timeout)
    per_loop = _async_clients.get(loop)
    if per_loop is None:
        per_loop = {}
        _async_clients[loop] = per_loop
    client = per_loop.get(key)
    if client is not None and not client.is_closed:
        return client
    client = _REAL_ASYNC_CLIENT(timeout=key, limits=_POOL_LIMITS)
    per_loop[key] = client
    return client


def close_pooled_clients() -> None:
    """Close all pooled synchronous HTTP clients (safe to call repeatedly / on shutdown)."""
    with _sync_lock:
        clients = list(_sync_clients.values())
        _sync_clients.clear()
    for client in clients:
        try:
            if not client.is_closed:
                client.close()
        except Exception:
            pass


async def aclose_pooled_clients() -> None:
    """Close pooled async HTTP clients bound to the current running event loop."""
    loop = asyncio.get_running_loop()
    per_loop = _async_clients.pop(loop, None) or {}
    for client in per_loop.values():
        try:
            if not client.is_closed:
                await client.aclose()
        except Exception:
            pass


atexit.register(close_pooled_clients)


def _is_retryable_status(status_code: int) -> bool:
    return status_code in TRANSIENT_STATUS_CODES


def _parse_retry_after_seconds(resp: httpx.Response | None) -> float | None:
    if resp is None or resp.status_code not in {429, 503}:
        return None
    headers = getattr(resp, "headers", None)
    if not headers:
        return None
    raw = headers.get("Retry-After") or headers.get("retry-after")
    if not raw:
        return None
    raw_str = str(raw).strip()
    try:
        delay = float(raw_str)
        if delay >= 0:
            return min(delay, _MAX_RETRY_AFTER_SECONDS)
    except ValueError:
        pass
    try:
        parsed = email.utils.parsedate_to_datetime(raw_str)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        delta = (parsed - dt.datetime.now(dt.timezone.utc)).total_seconds()
        return min(max(0.0, delta), _MAX_RETRY_AFTER_SECONDS)
    except Exception:
        return None


def _retry_delay(resp: httpx.Response | None, attempt: int, base_delay: float) -> float:
    retry_after = _parse_retry_after_seconds(resp)
    if retry_after is not None:
        return retry_after
    return base_delay * (2 ** attempt)


def post_with_retry_sync(
    url: str,
    *,
    json: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: float = 120.0,
    max_attempts: int = 3,
    base_delay: float = 0.25,
    client_cls: Any = _REAL_SYNC_CLIENT,
) -> httpx.Response:
    attempts = max(1, int(max_attempts))
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            if client_cls is _REAL_SYNC_CLIENT:
                client = _pooled_sync_client(timeout)
                resp = client.post(url, json=json, headers=headers) if headers else client.post(url, json=json)
            else:
                with client_cls(timeout=timeout) as client:
                    resp = client.post(url, json=json, headers=headers) if headers else client.post(url, json=json)
            if _is_retryable_status(resp.status_code) and attempt + 1 < attempts:
                time.sleep(_retry_delay(resp, attempt, base_delay))
                continue
            resp.raise_for_status()
            return resp
        except (httpx.TimeoutException, httpx.ConnectError) as exc:
            last_exc = exc
            if attempt + 1 < attempts:
                time.sleep(base_delay * (2 ** attempt))
                continue
            raise
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            if _is_retryable_status(exc.response.status_code) and attempt + 1 < attempts:
                time.sleep(_retry_delay(exc.response, attempt, base_delay))
                continue
            raise
    assert last_exc is not None
    raise last_exc


async def post_with_retry_async(
    url: str,
    *,
    json: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: float = 120.0,
    max_attempts: int = 3,
    base_delay: float = 0.25,
    client_cls: Any = _REAL_ASYNC_CLIENT,
) -> httpx.Response:
    attempts = max(1, int(max_attempts))
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            if client_cls is _REAL_ASYNC_CLIENT:
                client = _pooled_async_client(timeout)
                resp = await (client.post(url, json=json, headers=headers) if headers else client.post(url, json=json))
            else:
                async with client_cls(timeout=timeout) as client:
                    resp = await (client.post(url, json=json, headers=headers) if headers else client.post(url, json=json))
            if _is_retryable_status(resp.status_code) and attempt + 1 < attempts:
                await asyncio.sleep(_retry_delay(resp, attempt, base_delay))
                continue
            resp.raise_for_status()
            return resp
        except (httpx.TimeoutException, httpx.ConnectError) as exc:
            last_exc = exc
            if attempt + 1 < attempts:
                await asyncio.sleep(base_delay * (2 ** attempt))
                continue
            raise
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            if _is_retryable_status(exc.response.status_code) and attempt + 1 < attempts:
                await asyncio.sleep(_retry_delay(exc.response, attempt, base_delay))
                continue
            raise
    assert last_exc is not None
    raise last_exc
