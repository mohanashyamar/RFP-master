"""Per-request organization scope for HTTP, MCP, and CLI."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from local_rag.org.context import reset_active_org_id, set_active_org_id
from local_rag.org.isolation import assert_node_in_org, assert_org_id
from local_rag.security.api_key_registry import assert_api_key_allows_org
from local_rag.org_registry import get_org_registry
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.operations import collection_project_ids_for_scope
from local_rag.org.mcp_default_org import get_default_mcp_org_id
from local_rag.workspace.org import project_ids_for_org


@dataclass(frozen=True)
class OrgScopeContext:
    org_id: str
    scope_node_id: str
    project_ids: list[str]


def resolve_org_scope(org_id: str, scope_node_id: str | None) -> OrgScopeContext:
    """Resolve organization scope to structure node and collection project ids."""
    assert_org_id(org_id)
    manifest = load_workspace()
    if manifest.organization_by_id(org_id) is None:
        raise ValueError(f"Organization not found: {org_id}")
    if scope_node_id:
        assert_node_in_org(scope_node_id, org_id)
        resolved_scope = scope_node_id
        project_ids = collection_project_ids_for_scope(resolved_scope)
    else:
        root = manifest.org_root(org_id)
        if root is None:
            raise ValueError(f"Organization not found: {org_id}")
        resolved_scope = root.id
        project_ids = project_ids_for_org(org_id)
    return OrgScopeContext(
        org_id=org_id,
        scope_node_id=resolved_scope,
        project_ids=project_ids,
    )


def assert_org_query_allowed(org_id: str) -> None:
    """Block MCP/API query paths while the operator has stopped the organization."""
    if get_org_registry().is_org_stopped(org_id):
        raise ValueError(
            f"Organization {org_id!r} is stopped. "
            "Start the organization from the dashboard before querying."
        )


def ensure_org_warmed(org_id: str) -> None:
    """Lazy-warm org vector store and project registry entries (no process restart)."""
    registry = get_org_registry()
    if registry.is_org_stopped(org_id):
        return
    if registry.is_org_running(org_id):
        return
    try:
        registry.start_org(org_id)
    except KeyError as exc:
        raise ValueError(f"Organization has no collections or cannot be warmed: {org_id}") from exc


def validate_tool_org_id(org_id: str) -> None:
    """Validate org_id for MCP tools (raises OrgIsolationError or ValueError)."""
    org_id = (org_id or "").strip()
    if not org_id:
        raise ValueError("org_id is required")
    assert_org_id(org_id)
    assert_api_key_allows_org(org_id)
    manifest = load_workspace(create_if_missing=False)
    if manifest is None or manifest.organization_by_id(org_id) is None:
        raise ValueError(f"Organization not found: {org_id}")


def resolve_effective_org_id(org_id: str | None) -> str:
    """
    Resolve org_id for MCP tools: explicit argument wins, then X-Org-Id header default.
    """
    effective = (org_id or "").strip() or (get_default_mcp_org_id() or "").strip()
    if not effective:
        raise ValueError(
            "org_id is required (pass org_id on the tool call or set X-Org-Id on the MCP connection)"
        )
    validate_tool_org_id(effective)
    return effective


@contextmanager
def org_request_scope(
    org_id: str,
    *,
    scope_node_id: str | None = None,
    warm: bool = True,
) -> Iterator[OrgScopeContext]:
    """
    Establish active org context for one request or MCP tool invocation.

    When ``warm`` is True, ensures OrgRegistry has loaded the org index (lazy on first use).
    """
    scope = resolve_org_scope(org_id, scope_node_id)
    if warm and scope.project_ids:
        ensure_org_warmed(scope.org_id)
    token = set_active_org_id(scope.org_id)
    try:
        yield scope
    finally:
        reset_active_org_id(token)
