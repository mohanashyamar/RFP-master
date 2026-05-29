"""Org-scoped API key registry."""

from __future__ import annotations

import json

import pytest

from local_rag.org.isolation import OrgIsolationError
from local_rag.security.api_key_registry import (
    assert_api_key_allows_org,
    authenticate_api_key,
    bind_request_api_key_scope,
    load_scoped_api_keys,
    _parse_scoped_keys,
)


def test_parse_scoped_keys_admin_and_tenant() -> None:
    raw = json.dumps({"admin": ["*"], "tenant": ["org-a", "org-b"]})
    registry = _parse_scoped_keys(raw)
    assert "*" in registry["admin"]
    assert registry["tenant"] == frozenset({"org-a", "org-b"})


def test_authenticate_legacy_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SMARTD_API_KEYS", raising=False)
    monkeypatch.setenv("SMARTD_API_KEY", "legacy-secret")
    assert authenticate_api_key("legacy-secret") is not None
    assert authenticate_api_key("wrong") is None


def test_authenticate_scoped_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({"k-a": ["org-a"], "k-b": ["org-b"]}),
    )
    auth_a = authenticate_api_key("k-a")
    assert auth_a is not None
    assert auth_a.org_scope == frozenset({"org-a"})
    assert authenticate_api_key("missing") is None


def test_assert_api_key_allows_org_scoped() -> None:
    bind_request_api_key_scope(frozenset({"org-a"}))
    try:
        assert_api_key_allows_org("org-a")
        with pytest.raises(OrgIsolationError):
            assert_api_key_allows_org("org-b")
    finally:
        bind_request_api_key_scope(None)


def test_assert_api_key_allows_org_admin() -> None:
    bind_request_api_key_scope(frozenset({"*"}))
    try:
        assert_api_key_allows_org("any-org")
    finally:
        bind_request_api_key_scope(None)


def test_load_scoped_keys_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SMARTD_API_KEYS", raising=False)
    assert load_scoped_api_keys() == {}
