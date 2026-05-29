"""Enforce org-scoped API keys on organization routes."""

from __future__ import annotations

from fastapi import HTTPException

from local_rag.org.isolation import OrgIsolationError
from local_rag.security.api_key_registry import assert_api_key_allows_org


def assert_caller_may_access_org(org_id: str) -> str:
    try:
        assert_api_key_allows_org(org_id)
    except OrgIsolationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return org_id
