"""Organization isolation guards — no cross-org reads or mutations."""

from __future__ import annotations

from local_rag.logger import log
from local_rag.org.context import get_active_org_id
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.org import node_org_id, project_ids_for_org
from local_rag.workspace.schema import StructureNode, WorkspaceManifest


class OrgIsolationError(ValueError):
    """Raised when an operation would cross organization boundaries."""


ORG_CONTEXT_REQUIRED_MSG = "Organization context is required."


def effective_org_id(override: str | None = None) -> str | None:
    return override or get_active_org_id()


def assert_org_id(org_id: str | None, *, message: str = ORG_CONTEXT_REQUIRED_MSG) -> str:
    if not org_id:
        raise OrgIsolationError(message)
    manifest = load_workspace()
    if manifest.organization_by_id(org_id) is None:
        raise OrgIsolationError(f"Organization not found: {org_id}")
    return org_id


def require_org_id(override: str | None = None, *, message: str = ORG_CONTEXT_REQUIRED_MSG) -> str:
    """Resolve active or explicit org and validate it exists in the workspace."""
    return assert_org_id(effective_org_id(override), message=message)


def resolve_org_id_for_ingest(
    project_id: str | None = None,
    *,
    override: str | None = None,
) -> str | None:
    """Best-effort org for ingest: explicit/active context, else project's workspace org."""
    oid = effective_org_id(override)
    if oid:
        return oid
    if not project_id:
        return None
    from local_rag.org.storage import resolve_project_org_context

    org_id, _node_id = resolve_project_org_context(project_id)
    return org_id


def require_org_for_ingest(
    project_id: str | None = None,
    *,
    override: str | None = None,
    message: str = ORG_CONTEXT_REQUIRED_MSG,
) -> str:
    """Require org for ingest; derive from ``project_id`` when request context has no active org."""
    oid = resolve_org_id_for_ingest(project_id, override=override)
    return assert_org_id(oid, message=message)


def assert_node_in_org(
    node_id: str,
    org_id: str | None,
    *,
    manifest: WorkspaceManifest | None = None,
) -> StructureNode:
    ws = manifest or load_workspace()
    node = ws.node_by_id(node_id)
    if node is None:
        raise OrgIsolationError(f"Node not found: {node_id}")
    if not org_id:
        org_id = require_org_id()
    resolved = node_org_id(node, ws)
    if resolved != org_id:
        log.warning(
            "[security] Cross-org access denied node=%s org=%s resolved=%s",
            node_id,
            org_id,
            resolved,
        )
        raise OrgIsolationError(
            f"Node {node_id} belongs to organization {resolved!r}, not {org_id!r}.",
        )
    return node


def assert_project_in_org(project_id: str, org_id: str | None = None) -> None:
    oid = org_id if org_id is not None else require_org_id()
    allowed = set(project_ids_for_org(oid))
    if project_id not in allowed:
        log.warning(
            "[security] Cross-org access denied project=%s org=%s",
            project_id,
            oid,
        )
        raise OrgIsolationError(
            f"Project {project_id!r} is not part of organization {oid!r}.",
        )


def assert_parent_in_org(parent_id: str, org_id: str | None) -> None:
    resolved_org = org_id if org_id is not None else require_org_id()
    assert_node_in_org(parent_id, resolved_org)


def filter_project_ids_for_org(
    project_ids: list[str],
    org_id: str | None = None,
) -> list[str]:
    oid = org_id if org_id is not None else require_org_id()
    allowed = set(project_ids_for_org(oid))
    return [pid for pid in project_ids if pid in allowed]
