"""Sanitized client-facing error messages (no internal IDs or SDK leakage)."""

from __future__ import annotations

from fastapi import HTTPException

from local_rag.logger import log

ACCESS_DENIED_DETAIL = "Access denied."
SCOPE_ERROR_DETAIL = "Access denied or invalid scope."
LLM_UNAVAILABLE_DETAIL = "LLM service unavailable. Try again later."
INTERNAL_GENERATION_DETAIL = "Generation failed. Check server logs."


def client_safe_message(exc: Exception, *, context: str, default: str = INTERNAL_GENERATION_DETAIL) -> str:
    """Map an exception to a safe client string; full detail is logged server-side."""
    _ = context
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return "Connection failed."
    message = str(exc).lower()
    if "auth" in message or "401" in message or "403" in message:
        return "Authentication rejected."
    if "timeout" in message:
        return "Timeout."
    return default


def log_and_raise_http(
    exc: Exception,
    *,
    status_code: int,
    safe_detail: str,
    context: str,
    log_level: str = "warning",
) -> None:
    """Log the real exception and raise HTTPException with a sanitized detail."""
    log_fn = getattr(log, log_level, log.warning)
    log_fn("[%s] %s: %s", context, type(exc).__name__, exc)
    raise HTTPException(status_code=status_code, detail=safe_detail) from exc
