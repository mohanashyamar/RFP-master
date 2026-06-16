"""Org-scoped API key credential checks (shared by REST and MCP)."""

from __future__ import annotations

from local_rag.org.isolation import OrgIsolationError
from local_rag.security.api_key_registry import get_request_api_key_scope
from local_rag.security.request_principal import get_request_principal


def is_platform_scoped_api_key() -> bool:
    """True when the current request uses an API key with wildcard org scope."""
    if get_request_principal() is not None:
        return False
    scope = get_request_api_key_scope()
    return scope is not None and "*" in scope


def assert_org_scoped_api_key(org_id: str) -> None:
    """Reject platform-scoped API keys on org-level operations."""
    if not is_platform_scoped_api_key():
        return
    from local_rag.db.audit import audit_log
    from local_rag.logger import log

    log.warning(
        "[security] Org access denied for platform-scoped API key org_id=%s",
        org_id,
    )
    audit_log(
        action="platform_key_denied",
        org_id=org_id,
        resource_type="api_security",
        metadata={"reason": "platform_scoped_api_key"},
    )
    raise OrgIsolationError(
        "Org-scoped API key required for organization operations. "
        "Platform-wide (*) keys cannot access org-level endpoints."
    )
