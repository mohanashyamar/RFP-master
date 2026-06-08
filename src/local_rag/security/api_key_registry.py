"""API key authentication and per-organization scope (multi-tenant)."""

from __future__ import annotations

import hmac
import json
import os
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from local_rag.org.isolation import OrgIsolationError
from local_rag.runtime.security_flags import get_runtime_security_flags
from local_rag.security.api_key_hash import hash_api_key_secret

_API_KEY_HEADER = "X-API-Key"
_ADMIN_SCOPE = frozenset({"*"})
_request_scope: ContextVar[frozenset[str] | None] = ContextVar("api_key_org_scope", default=None)


@dataclass(frozen=True)
class ApiKeyAuthResult:
    org_scope: frozenset[str]


def _keys_match(provided: str, expected: str) -> bool:
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def _match_scope_in_registry(
    provided: str,
    registry: dict[str, frozenset[str]],
) -> frozenset[str] | None:
    """Scan all registry entries (no early dict lookup) to reduce timing leaks."""
    provided_hash = hash_api_key_secret(provided)
    matched: frozenset[str] | None = None
    for secret, scope in registry.items():
        is_match = _keys_match(provided, secret) or _keys_match(
            provided_hash, hash_api_key_secret(secret)
        )
        if is_match and matched is None:
            matched = scope
    return matched


def _parse_scoped_keys(raw: str) -> dict[str, frozenset[str]]:
    """Parse SMARTD_API_KEYS JSON: {\"secret\": [\"org-a\"], \"admin\": [\"*\"]}."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("SMARTD_API_KEYS must be a JSON object mapping key -> org id list")
    registry: dict[str, frozenset[str]] = {}
    for key, org_ids in data.items():
        secret = str(key).strip()
        if not secret:
            continue
        if org_ids == "*" or org_ids == ["*"]:
            registry[secret] = _ADMIN_SCOPE
            continue
        if not isinstance(org_ids, list):
            raise ValueError(f"SMARTD_API_KEYS entry for key must be a list or '*': {secret!r}")
        registry[secret] = frozenset(str(oid).strip() for oid in org_ids if str(oid).strip())
    return registry


def load_scoped_api_keys() -> dict[str, frozenset[str]]:
    raw = os.getenv("SMARTD_API_KEYS", "").strip()
    registry: dict[str, frozenset[str]] = {}
    if raw:
        registry.update(_parse_scoped_keys(raw))
    if os.getenv("PROJECT_STORE", "").strip().lower() == "postgres":
        from local_rag.db.postgres import is_postgres_store_enabled
        from local_rag.security.api_key_cache import load_cached_postgres_api_keys
        from local_rag.security.postgres_api_keys import load_postgres_api_keys

        if is_postgres_store_enabled():
            registry.update(load_cached_postgres_api_keys(load_postgres_api_keys))
    return registry


def legacy_admin_key() -> str:
    return os.getenv("SMARTD_API_KEY", "").strip()


def authenticate_api_key(provided: str) -> ApiKeyAuthResult | None:
    """
    Validate API key and return allowed org scope.

    Returns None when the key is invalid. Raises nothing — callers return 401.
    """
    provided = (provided or "").strip()
    if not provided:
        return None
    registry = load_scoped_api_keys()
    return authenticate_api_key_with_registry(provided, registry=registry)


def authenticate_api_key_with_registry(
    provided: str,
    *,
    registry: dict[str, frozenset[str]],
) -> ApiKeyAuthResult | None:
    provided = (provided or "").strip()
    if not provided:
        return None
    if registry:
        scope = _match_scope_in_registry(provided, registry)
        if scope is None:
            return None
        if os.getenv("PROJECT_STORE", "").strip().lower() == "postgres":
            from local_rag.security.postgres_api_keys import touch_api_key_last_used

            touch_api_key_last_used(hash_api_key_secret(provided))
        return ApiKeyAuthResult(org_scope=scope)
    expected = legacy_admin_key()
    if not expected:
        return None
    if _keys_match(provided, expected):
        return ApiKeyAuthResult(org_scope=_ADMIN_SCOPE)
    return None


def production_requires_api_key() -> bool:
    flags = get_runtime_security_flags()
    dev_mode = flags.dev_mode
    insecure_enabled = flags.allow_insecure_api
    if dev_mode:
        return False
    return not insecure_enabled


def bind_request_api_key_scope(scope: frozenset[str] | None) -> None:
    _request_scope.set(scope)


def get_request_api_key_scope() -> frozenset[str] | None:
    return _request_scope.get()


def assert_api_key_allows_org(org_id: str) -> None:
    """Raise OrgIsolationError when the current key may not access org_id."""
    scope = get_request_api_key_scope()
    if scope is None:
        return
    oid = (org_id or "").strip()
    if not oid:
        raise OrgIsolationError("org_id is required")
    if "*" in scope:
        return
    if oid not in scope:
        raise OrgIsolationError(
            f"API key is not authorized for organization {oid!r}. "
            f"Allowed organizations: {', '.join(sorted(scope))}"
        )


def resolve_api_key_from_headers(headers: Any) -> str:
    return str(headers.get(_API_KEY_HEADER) or "").strip()
