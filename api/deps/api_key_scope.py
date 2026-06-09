"""Enforce org-scoped API keys on organization routes."""

from __future__ import annotations

from local_rag.org.isolation import OrgIsolationError
from local_rag.db.organization_store import is_org_active
from local_rag.security.api_key_registry import assert_api_key_allows_org

from api.errors import raise_from_exception
from fastapi import HTTPException


def assert_caller_may_access_org(org_id: str) -> str:
    if not is_org_active(org_id):
        raise HTTPException(status_code=403, detail=f"Organization is inactive: {org_id}")
    try:
        assert_api_key_allows_org(org_id)
    except OrgIsolationError as exc:
        raise_from_exception(exc, status_code=403)
    return org_id
