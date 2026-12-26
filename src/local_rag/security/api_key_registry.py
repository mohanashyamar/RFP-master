"""API key authentication and per-organization scope (multi-tenant)."""

from __future__ import annotations

import hmac
import json
import os
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError
from local_rag.runtime.security_flags import get_runtime_security_flags
from local_rag.security.api_key_hash import hash_api_key_secret
from local_rag.security.org_roles import API_KEY_ROLE_MEMBER, API_KEY_ROLE_READONLY, normalize_api_key_role

_API_KEY_HEADER = "X-API-Key"
_ADMIN_SCOPE = frozenset({"*"})
_request_scope: ContextVar[frozenset[str] | None] = ContextVar("api_key_org_scope", default=None)
_request_org_roles: ContextVar[dict[str, str] | None] = ContextVar("api_key_org_roles", default=None)


@dataclass(frozen=True)
class ApiKeyAuthResult:
    org_scope: frozenset[str]
    org_roles: dict[str, str] = field(default_factory=dict)


def _keys_match(provided: str, expected: str) -> bool:
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def _org_scope_from_string(item: str) -> tuple[str, str] | None:
    org_id = item.strip()
    if not org_id or org_id == "*":
        return None
    return org_id, API_KEY_ROLE_MEMBER


def _org_scope_from_object(item: dict) -> tuple[str, str] | None:
    org_id = str(item.get("org") or item.get("org_id") or "").strip()
    if not org_id:
        return None
    role = normalize_api_key_role(str(item.get("role") or API_KEY_ROLE_MEMBER))
    return org_id, role


def _parse_org_scope_entries(entries: object) -> tuple[frozenset[str], dict[str, str]]:
    if entries == "*" or entries == ["*"]:
        return _ADMIN_SCOPE, {}
    if not isinstance(entries, list):
        raise ValueError("SMARTD_API_KEYS org entry must be a list or '*'")
    org_ids: set[str] = set()
    org_roles: dict[str, str] = {}
    for item in entries:
        parsed: tuple[str, str] | None = None
        if isinstance(item, str):
            parsed = _org_scope_from_string(item)
        elif isinstance(item, dict):
            parsed = _org_scope_from_object(item)
        else:
            raise ValueError("SMARTD_API_KEYS list entries must be org id strings or objects")
        if parsed is None:
            continue
        org_id, role = parsed
        org_ids.add(org_id)
        org_roles[org_id] = role
    return frozenset(org_ids), org_roles


def _parse_scoped_keys(raw: str) -> tuple[dict[str, frozenset[str]], dict[str, dict[str, str]]]:
    """Parse SMARTD_API_KEYS JSON with optional per-org roles."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("SMARTD_API_KEYS must be a JSON object mapping key -> org id list")
    registry: dict[str, frozenset[str]] = {}
    role_maps: dict[str, dict[str, str]] = {}
    for key, org_ids in data.items():
        secret = str(key).strip()
        if not secret:
            continue
        scope, roles = _parse_org_scope_entries(org_ids)
        registry[secret] = scope
        role_maps[secret] = roles
    return registry, role_maps


def _is_sha256_hex(value: str) -> bool:
    return len(value) == 64 and all(ch in "0123456789abcdefABCDEF" for ch in value)


def _match_scope_in_registry(
    provided: str,
    registry: dict[str, frozenset[str]],
) -> tuple[frozenset[str] | None, str | None]:
    """Scan registry entries; return matched scope and registry key."""
    provided_hash = hash_api_key_secret(provided)
    matched_scope: frozenset[str] | None = None
    matched_key: str | None = None
    for secret, scope in registry.items():
        # Postgres registries store 64-char hex SHA-256 hashes: never allow pass-the-hash.
        if _is_sha256_hex(secret):
            is_match = _keys_match(provided_hash, secret.lower())
        else:
            is_match = _keys_match(provided, secret)
        if is_match and matched_scope is None:
            matched_scope = scope
            matched_key = secret
    return matched_scope, matched_key


def load_scoped_api_keys() -> dict[str, frozenset[str]]:
    registry, _role_maps = load_scoped_api_key_registries()
    return registry


def load_scoped_api_key_registries() -> tuple[dict[str, frozenset[str]], dict[str, dict[str, str]]]:
    registry: dict[str, frozenset[str]] = {}
    role_maps: dict[str, dict[str, str]] = {}
    postgres_mode = os.getenv("PROJECT_STORE", "").strip().lower() == "postgres"
    if postgres_mode:
        from local_rag.db.postgres import is_postgres_store_enabled

        if is_postgres_store_enabled():
            from local_rag.security.api_key_cache import load_cached_postgres_api_key_registries
            from local_rag.security.postgres_api_keys import load_postgres_api_key_registries

            pg_registry, pg_roles = load_cached_postgres_api_key_registries(load_postgres_api_key_registries)
            registry.update(pg_registry)
            role_maps.update(pg_roles)
            return registry, role_maps
    raw = os.getenv("SMARTD_API_KEYS", "").strip()
    if raw:
        env_registry, env_roles = _parse_scoped_keys(raw)
        registry.update(env_registry)
        role_maps.update(env_roles)
    return registry, role_maps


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
    registry, role_maps = load_scoped_api_key_registries()
    return authenticate_api_key_with_registry(
        provided,
        registry=registry,
        role_maps=role_maps,
    )


def authenticate_api_key_with_registry(
    provided: str,
    *,
    registry: dict[str, frozenset[str]],
    role_maps: dict[str, dict[str, str]] | None = None,
) -> ApiKeyAuthResult | None:
    provided = (provided or "").strip()
    if not provided:
        return None
    roles_by_key = role_maps or {}
    if registry:
        scope, matched_key = _match_scope_in_registry(provided, registry)
        if scope is None:
            return None
        raw_roles = roles_by_key.get(matched_key or "")
        if role_maps is not None:
            resolved_roles: dict[str, str] = {}
            for oid in scope:
                if oid == "*":
                    continue
                if raw_roles is not None and oid in raw_roles:
                    resolved_roles[oid] = raw_roles[oid]
                else:
                    # Fail closed when a role-map entry is missing for an org in scope.
                    resolved_roles[oid] = API_KEY_ROLE_READONLY
        else:
            resolved_roles = dict(raw_roles or {})
        if os.getenv("PROJECT_STORE", "").strip().lower() == "postgres":
            from local_rag.security.postgres_api_keys import touch_api_key_last_used

            touch_api_key_last_used(hash_api_key_secret(provided))
        return ApiKeyAuthResult(org_scope=scope, org_roles=resolved_roles)
    expected = legacy_admin_key()
    if not expected:
        return None
    if _keys_match(provided, expected):
        return ApiKeyAuthResult(org_scope=_ADMIN_SCOPE, org_roles={})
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


def bind_request_api_key_org_roles(roles: dict[str, str] | None) -> None:
    _request_org_roles.set(roles)


def get_request_api_key_scope() -> frozenset[str] | None:
    return _request_scope.get()


def get_request_api_key_org_roles() -> dict[str, str] | None:
    return _request_org_roles.get()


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
        log.warning("[security] API key org isolation denied org=%s", oid)
        raise OrgIsolationError(
            f"API key is not authorized for organization {oid!r}. "
            f"Allowed organizations: {', '.join(sorted(scope))}"
        )


def resolve_api_key_from_headers(headers: Any) -> str:
    return str(headers.get(_API_KEY_HEADER) or "").strip()


def warn_platform_scoped_api_keys() -> None:
    """Log when any configured API key grants platform-wide (*) org scope."""
    registry, _role_maps = load_scoped_api_key_registries()
    platform_key_count = sum(1 for scope in registry.values() if "*" in scope)
    if platform_key_count <= 0:
        return
    log.warning(
        "[security] %d platform-scoped API key(s) detected (org scope '*'). "
        "Each grants admin access to all organizations; use per-org keys in production.",
        platform_key_count,
    )
