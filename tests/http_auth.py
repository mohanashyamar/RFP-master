"""API key headers for route tests that now require an authenticated caller."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

import pytest

ORG_KEY = "pytest-org-key"
ADMIN_KEY = "pytest-admin-key"


def install_api_keys(monkeypatch: pytest.MonkeyPatch, *org_ids: str) -> None:
    """Register one org-scoped key and one platform admin key."""
    scopes = {ORG_KEY: list(org_ids) or ["org-a"], ADMIN_KEY: ["*"]}
    monkeypatch.setenv("SMARTD_API_KEYS", json.dumps(scopes))
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    from local_rag.runtime.security_flags import reset_runtime_security_flags_for_tests

    reset_runtime_security_flags_for_tests()


def org_headers(org_id: str | None = None) -> dict[str, str]:
    headers = {"X-API-Key": ORG_KEY}
    if org_id:
        headers["X-Org-Id"] = org_id
    return headers


def admin_headers() -> dict[str, str]:
    return {"X-API-Key": ADMIN_KEY}


@contextmanager
def org_admin_request(monkeypatch: pytest.MonkeyPatch, org_id: str) -> Iterator[dict[str, str]]:
    """JWT headers for an organization administrator.

    Structure mutations require an org admin. Platform ``*`` API keys are
    rejected on org-level routes, and org API keys are members only.
    """
    from local_rag.security.jwt_auth import create_access_token
    from local_rag.security.user_scope_cache import UserScopeSnapshot

    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    token, _jti = create_access_token("org-admin-1", token_version=1, is_platform_admin=False)
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={org_id: "org_admin"},
        token_version=1,
    )
    with (
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot),
        patch("api.deps.org_role.load_user_scope_snapshot", return_value=snapshot),
        patch("api.middleware.api_key.get_user_by_id", return_value=None),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None),
    ):
        yield {"Authorization": f"Bearer {token}", "X-Org-Id": org_id}
