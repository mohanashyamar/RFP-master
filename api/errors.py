"""RFC 7807-inspired API error helpers."""

from __future__ import annotations

from enum import Enum
from typing import Any

from fastapi import HTTPException

from local_rag.org.isolation import OrgIsolationError

REQUEST_COULD_NOT_BE_PROCESSED = "Request could not be processed."
PROJECT_STORE_POSTGRES_REQUIRED_FOR_KEYS = "Set PROJECT_STORE=postgres for DB-backed keys."


class ErrorCode(str, Enum):
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    PLATFORM_ADMIN_REQUIRED = "PLATFORM_ADMIN_REQUIRED"
    ORG_NOT_FOUND = "ORG_NOT_FOUND"
    ORG_ACCESS_DENIED = "ORG_ACCESS_DENIED"
    REQUEST_INVALID = "REQUEST_INVALID"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    RATE_LIMIT_EXCEEDED = "RATE_LIMIT_EXCEEDED"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    FORBIDDEN = "FORBIDDEN"
    EGRESS_DENIED = "EGRESS_DENIED"
    MFA_REQUIRED = "MFA_REQUIRED"
    BOT_VERIFICATION_FAILED = "bot_verification_failed"


_ERROR_TYPE_BASE = "https://smartd.local/errors"


def problem_detail(
    *,
    code: ErrorCode,
    detail: str,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "type": f"{_ERROR_TYPE_BASE}/{code.value.lower().replace('_', '-')}",
        "code": code.value,
        "detail": detail,
    }
    if correlation_id:
        payload["correlation_id"] = correlation_id
    return payload


def raise_problem(
    status_code: int,
    *,
    code: ErrorCode,
    detail: str,
    correlation_id: str | None = None,
) -> None:
    raise HTTPException(
        status_code=status_code,
        detail=problem_detail(code=code, detail=detail, correlation_id=correlation_id),
    )


def map_org_isolation_error(exc: OrgIsolationError) -> tuple[int, ErrorCode, str]:
    from local_rag.logger import log

    message = str(exc) or "Organization access denied."
    log.warning("[security] Org isolation: %s", message)
    lowered = message.lower()
    if "not found" in lowered:
        return 404, ErrorCode.ORG_NOT_FOUND, "Organization not found."
    if "required" in lowered:
        return 400, ErrorCode.REQUEST_INVALID, "Organization scope is required."
    return 403, ErrorCode.ORG_ACCESS_DENIED, "Access denied."


def raise_from_exception(
    exc: Exception,
    *,
    status_code: int = 400,
    fallback_detail: str = REQUEST_COULD_NOT_BE_PROCESSED,
    correlation_id: str | None = None,
) -> None:
    if isinstance(exc, OrgIsolationError):
        mapped_status, code, detail = map_org_isolation_error(exc)
        raise_problem(
            mapped_status,
            code=code,
            detail=detail,
            correlation_id=correlation_id,
        )
    code_by_status = {
        404: ErrorCode.NOT_FOUND,
        409: ErrorCode.CONFLICT,
        422: ErrorCode.VALIDATION_ERROR,
    }
    raise_problem(
        status_code,
        code=code_by_status.get(status_code, ErrorCode.REQUEST_INVALID),
        detail=fallback_detail,
        correlation_id=correlation_id,
    )
