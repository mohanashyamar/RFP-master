"""Typed errors raised by the Nexus RAG SDK."""

from __future__ import annotations

from typing import Any


class NexusError(Exception):
    """Base error for SDK failures."""


class NexusAPIError(NexusError):
    """HTTP error returned by the Nexus RAG API."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        code: str | None = None,
        detail: Any = None,
        correlation_id: str | None = None,
        body: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.detail = detail
        self.correlation_id = correlation_id
        self.body = body


class NexusAuthError(NexusAPIError):
    """401 or 403 from the API."""


class NexusNotFoundError(NexusAPIError):
    """404 from the API."""


class NexusConflictError(NexusAPIError):
    """409 from the API."""


class NexusRateLimitError(NexusAPIError):
    """429 from the API after retries are exhausted."""

    def __init__(self, message: str, *, retry_after: float | None = None, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class NexusTimeoutError(NexusError):
    """The request or an ingest wait exceeded the configured timeout."""


class NexusStreamError(NexusError):
    """The SSE generate stream emitted an error event or ended unexpectedly."""


def error_from_response(
    status_code: int,
    body: Any,
    *,
    correlation_id: str | None = None,
    retry_after: float | None = None,
) -> NexusAPIError:
    detail, code, body_correlation = _parse_error_body(body)
    cid = correlation_id or body_correlation
    message = _message_for(status_code, detail)
    kwargs = {
        "status_code": status_code,
        "code": code,
        "detail": detail,
        "correlation_id": cid,
        "body": body,
    }
    if status_code in {401, 403}:
        return NexusAuthError(message, **kwargs)
    if status_code == 404:
        return NexusNotFoundError(message, **kwargs)
    if status_code == 409:
        return NexusConflictError(message, **kwargs)
    if status_code == 429:
        return NexusRateLimitError(message, retry_after=retry_after, **kwargs)
    return NexusAPIError(message, **kwargs)


def _parse_error_body(body: Any) -> tuple[Any, str | None, str | None]:
    if not isinstance(body, dict):
        return body, None, None
    detail = body.get("detail", body)
    code = body.get("code") if isinstance(body.get("code"), str) else None
    correlation = body.get("correlation_id") if isinstance(body.get("correlation_id"), str) else None
    if isinstance(detail, dict):
        if code is None and isinstance(detail.get("code"), str):
            code = detail["code"]
        if correlation is None and isinstance(detail.get("correlation_id"), str):
            correlation = detail["correlation_id"]
        nested = detail.get("detail")
        if nested is not None:
            detail = nested
    return detail, code, correlation


def _message_for(status_code: int, detail: Any) -> str:
    if isinstance(detail, str) and detail.strip():
        return detail
    if isinstance(detail, list):
        parts = []
        for item in detail:
            if isinstance(item, dict) and item.get("msg"):
                parts.append(str(item["msg"]))
            else:
                parts.append(str(item))
        if parts:
            return "; ".join(parts)
    return f"Nexus RAG API request failed with HTTP {status_code}"
