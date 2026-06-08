"""Unit tests for user scope cache."""

from __future__ import annotations

import pytest

from local_rag.security.user_scope_cache import (
    UserScopeSnapshot,
    invalidate_user_scope_cache,
    load_user_scope_snapshot,
)


def test_user_scope_cache_reuses_loader_until_invalidated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USER_SCOPE_CACHE_TTL_SECONDS", "60")
    calls = {"n": 0}

    def _loader(user_id: str) -> UserScopeSnapshot | None:
        calls["n"] += 1
        return UserScopeSnapshot(
            is_active=True,
            is_platform_admin=False,
            org_grants=frozenset({"org-a"}),
            token_version=1,
        )

    invalidate_user_scope_cache()
    first = load_user_scope_snapshot("user-1", loader=_loader)
    second = load_user_scope_snapshot("user-1", loader=_loader)
    assert first == second
    assert calls["n"] == 1
    invalidate_user_scope_cache("user-1")
    load_user_scope_snapshot("user-1", loader=_loader)
    assert calls["n"] == 2
