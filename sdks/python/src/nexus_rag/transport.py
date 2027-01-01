"""Sync and async HTTP transports with retries."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Iterator, Mapping
from typing import Any

import httpx

from nexus_rag._headers import build_headers
from nexus_rag.errors import NexusTimeoutError, error_from_response
from nexus_rag.retry import RetryConfig, backoff_seconds, parse_retry_after, should_retry
from nexus_rag.sse import aiter_sse_events, iter_sse_events


class BaseTransport:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        access_token: str | None = None,
        org_id: str | None = None,
        timeout: float = 60.0,
        retry: RetryConfig | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.access_token = access_token
        self.org_id = org_id
        self.timeout = timeout
        self.retry = retry or RetryConfig()

    def set_access_token(self, token: str | None) -> None:
        self.access_token = token

    def _headers(self, extra: Mapping[str, str] | None, json_body: bool) -> dict[str, str]:
        return build_headers(
            api_key=self.api_key,
            access_token=self.access_token,
            org_id=self.org_id,
            extra=dict(extra) if extra else None,
            json_body=json_body,
        )

    def _url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return f"{self.base_url}{path}"


class SyncTransport(BaseTransport):
    def __init__(self, *, client: httpx.Client | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=self.timeout)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: Mapping[str, Any] | None = None,
        files: Any = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> Any:
        response = self._send(method, path, json=json, params=params, files=files, headers=headers, timeout=timeout)
        return _decode(response)

    def stream_sse(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> Iterator[Any]:
        extra = {"Accept": "text/event-stream"}
        if headers:
            extra.update(headers)
        attempt = 0
        while True:
            try:
                with self._client.stream(
                    method,
                    self._url(path),
                    json=json,
                    headers=self._headers(extra, json_body=json is not None),
                    timeout=timeout or self.timeout,
                ) as response:
                    if should_retry(method, response.status_code, attempt, self.retry.max_retries):
                        retry_after = parse_retry_after(response.headers.get("Retry-After"))
                        time.sleep(backoff_seconds(attempt, self.retry, retry_after))
                        attempt += 1
                        continue
                    if response.status_code >= 400:
                        raise error_from_response(
                            response.status_code,
                            _safe_json(response),
                            correlation_id=response.headers.get("X-Correlation-ID"),
                            retry_after=parse_retry_after(response.headers.get("Retry-After")),
                        )
                    yield from iter_sse_events(response.iter_lines())
                    return
            except httpx.TimeoutException as exc:
                raise NexusTimeoutError(str(exc)) from exc

    def _send(
        self,
        method: str,
        path: str,
        *,
        json: Any,
        params: Mapping[str, Any] | None,
        files: Any,
        headers: Mapping[str, str] | None,
        timeout: float | None,
    ) -> httpx.Response:
        attempt = 0
        while True:
            try:
                response = self._client.request(
                    method,
                    self._url(path),
                    json=json,
                    params=_clean_params(params),
                    files=files,
                    headers=self._headers(headers, json_body=json is not None and files is None),
                    timeout=timeout or self.timeout,
                )
            except httpx.TimeoutException as exc:
                raise NexusTimeoutError(str(exc)) from exc
            retry_after = parse_retry_after(response.headers.get("Retry-After"))
            if should_retry(method, response.status_code, attempt, self.retry.max_retries):
                time.sleep(backoff_seconds(attempt, self.retry, retry_after))
                attempt += 1
                continue
            if response.status_code >= 400:
                raise error_from_response(
                    response.status_code,
                    _safe_json(response),
                    correlation_id=response.headers.get("X-Correlation-ID"),
                    retry_after=retry_after,
                )
            return response


class AsyncTransport(BaseTransport):
    def __init__(self, *, client: httpx.AsyncClient | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=self.timeout)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: Mapping[str, Any] | None = None,
        files: Any = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> Any:
        response = await self._send(method, path, json=json, params=params, files=files, headers=headers, timeout=timeout)
        return _decode(response)

    async def stream_sse(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> AsyncIterator[Any]:
        extra = {"Accept": "text/event-stream"}
        if headers:
            extra.update(headers)
        attempt = 0
        while True:
            try:
                async with self._client.stream(
                    method,
                    self._url(path),
                    json=json,
                    headers=self._headers(extra, json_body=json is not None),
                    timeout=timeout or self.timeout,
                ) as response:
                    if should_retry(method, response.status_code, attempt, self.retry.max_retries):
                        retry_after = parse_retry_after(response.headers.get("Retry-After"))
                        await asyncio.sleep(backoff_seconds(attempt, self.retry, retry_after))
                        attempt += 1
                        continue
                    if response.status_code >= 400:
                        body = await _asafe_json(response)
                        raise error_from_response(
                            response.status_code,
                            body,
                            correlation_id=response.headers.get("X-Correlation-ID"),
                            retry_after=parse_retry_after(response.headers.get("Retry-After")),
                        )
                    async for event in aiter_sse_events(response.aiter_lines()):
                        yield event
                    return
            except httpx.TimeoutException as exc:
                raise NexusTimeoutError(str(exc)) from exc

    async def _send(
        self,
        method: str,
        path: str,
        *,
        json: Any,
        params: Mapping[str, Any] | None,
        files: Any,
        headers: Mapping[str, str] | None,
        timeout: float | None,
    ) -> httpx.Response:
        attempt = 0
        while True:
            try:
                response = await self._client.request(
                    method,
                    self._url(path),
                    json=json,
                    params=_clean_params(params),
                    files=files,
                    headers=self._headers(headers, json_body=json is not None and files is None),
                    timeout=timeout or self.timeout,
                )
            except httpx.TimeoutException as exc:
                raise NexusTimeoutError(str(exc)) from exc
            retry_after = parse_retry_after(response.headers.get("Retry-After"))
            if should_retry(method, response.status_code, attempt, self.retry.max_retries):
                await asyncio.sleep(backoff_seconds(attempt, self.retry, retry_after))
                attempt += 1
                continue
            if response.status_code >= 400:
                raise error_from_response(
                    response.status_code,
                    _safe_json(response),
                    correlation_id=response.headers.get("X-Correlation-ID"),
                    retry_after=retry_after,
                )
            return response


def _clean_params(params: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not params:
        return None
    return {key: value for key, value in params.items() if value is not None}


def _decode(response: httpx.Response) -> Any:
    if response.status_code == 204 or not response.content:
        return None
    content_type = response.headers.get("Content-Type", "")
    if "application/json" in content_type or response.content[:1] in {b"{", b"["}:
        return response.json()
    return response.text


def _safe_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return response.text


async def _asafe_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return (await response.aread()).decode("utf-8", errors="replace")
