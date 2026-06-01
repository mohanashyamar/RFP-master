"""Admin-only API dependencies."""

from __future__ import annotations

from fastapi import HTTPException

from local_rag.security.api_key_registry import get_request_api_key_scope


def require_admin() -> None:
    scope = get_request_api_key_scope()
    if scope is None or "*" not in scope:
        raise HTTPException(status_code=403, detail="Admin API key required.")
