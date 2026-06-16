"""Enforce org-scoped API keys on organization routes."""

from __future__ import annotations

from fastapi import HTTPException

from api.errors import ErrorCode, problem_detail, raise_from_exception
from local_rag.db.organization_store import is_org_active
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError
from local_rag.security.api_key_registry import (
    assert_api_key_allows_org,
    get_request_api_key_scope,
)
from local_rag.security.request_principal import get_request_principal


def assert_caller_may_access_org(org_id: str) -> str:
    if not is_org_active(org_id):
        log.warning("[security] Org access denied: inactive org_id=%s", org_id)
        raise HTTPException(status_code=403, detail=f"Organization is inactive: {org_id}")
    try:
        assert_api_key_allows_org(org_id)
    except OrgIsolationError as exc:
        log.warning("[security] Org access denied: API key scope violation org_id=%s reason=%s", org_id, exc)
        raise_from_exception(exc, status_code=403)
    try:
        from local_rag.security.org_scoped_credential import assert_org_scoped_api_key

        assert_org_scoped_api_key(org_id)
    except OrgIsolationError as exc:
        log.warning("[security] Org access denied: platform-scoped API key org_id=%s", org_id)
        from api.errors import ErrorCode, problem_detail

        raise HTTPException(
            status_code=403,
            detail=problem_detail(code=ErrorCode.FORBIDDEN, detail=str(exc)),
        ) from exc
    principal = get_request_principal()
    scope = get_request_api_key_scope()
    if principal is not None and scope is None:
        from api.deps.org_role import resolve_effective_org_role

        if resolve_effective_org_role(org_id) is None:
            log.warning(
                "[security] Org access denied: no membership user_id=%s org_id=%s",
                getattr(principal, "user_id", "unknown"),
                org_id,
            )
            raise HTTPException(
                status_code=403,
                detail=problem_detail(
                    code=ErrorCode.FORBIDDEN,
                    detail="Organization membership required.",
                ),
            )
    return org_id
