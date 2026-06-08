"""Platform admin API dependencies."""

from __future__ import annotations

from fastapi import HTTPException

from api.errors import ErrorCode, problem_detail
from local_rag.security.api_key_registry import get_request_api_key_scope


def require_platform_admin() -> None:
    """
    Platform admin via JWT (middleware binds scope {'*'}) or API key with '*' scope.
    """
    scope = get_request_api_key_scope()
    if scope is None or "*" not in scope:
        raise HTTPException(
            status_code=403,
            detail=problem_detail(
                code=ErrorCode.PLATFORM_ADMIN_REQUIRED,
                detail="Platform admin credentials required.",
            ),
        )


def require_admin() -> None:
    """Backward-compatible alias for require_platform_admin."""
    require_platform_admin()
