"""Document-level access control metadata and retrieval filtering."""

from __future__ import annotations

from local_rag.index.types import SearchResult
from local_rag.security.request_principal import RequestPrincipal, get_request_principal
from local_rag.workspace.schema import StructureNode

ACCESS_MODE_OPEN = "open"
ACCESS_MODE_RESTRICTED = "restricted"
ACCESS_READ_KEY = "access_read"
ACCESS_MODE_KEY = "access_mode"
PII_DETECTED_KEY = "pii_detected"


class AclResolutionError(RuntimeError):
    """Raised when workspace ACL metadata cannot be resolved for ingest."""


def _allowed_principals(raw: object) -> frozenset[str]:
    if not isinstance(raw, list):
        return frozenset()
    return frozenset(str(item).strip() for item in raw if str(item).strip())


def acl_fields_from_node(node: StructureNode | None) -> dict[str, str]:
    """Build Chroma-safe ACL metadata from a workspace structure node."""
    if node is None:
        return {ACCESS_MODE_KEY: ACCESS_MODE_OPEN}
    perms = node.permissions if isinstance(node.permissions, dict) else {}
    readers = _allowed_principals(perms.get("read"))
    if not readers:
        return {ACCESS_MODE_KEY: ACCESS_MODE_OPEN}
    if "*" in readers or "public" in readers:
        return {ACCESS_MODE_KEY: ACCESS_MODE_OPEN}
    ordered = sorted(readers)
    joined = ",".join(ordered)
    if len(joined) > 2048:
        raise AclResolutionError(
            "Document ACL exceeds 2048 characters; refusing to truncate the reader list.",
        )
    return {
        ACCESS_MODE_KEY: ACCESS_MODE_RESTRICTED,
        ACCESS_READ_KEY: joined,
    }


def _resolve_ingest_project_id() -> str:
    from local_rag.org.context import get_active_org_id
    from local_rag.project.context import get_active_project_id
    from local_rag.org.isolation import OrgIsolationError
    from local_rag.runtime_config.state import get_request_manifest

    active = get_request_manifest()
    if active is not None:
        project_id = str(getattr(active, "project_id", "") or "").strip()
        if project_id:
            return project_id
    project_id = (get_active_project_id() or "").strip()
    org_id = (get_active_org_id() or "").strip()
    if project_id and org_id:
        return project_id
    raise OrgIsolationError(
        "ACL resolution requires an active project manifest or org/project context.",
    )


def acl_fields_for_ingest() -> dict[str, str]:
    """Resolve ACL metadata for chunks in the active ingest scope."""
    from local_rag.logger import log
    from local_rag.org.storage import resolve_project_org_context
    from local_rag.workspace.loader import load_workspace

    project_id = _resolve_ingest_project_id()
    _org_id, node_id = resolve_project_org_context(project_id)
    if not node_id:
        return acl_fields_from_node(None)
    try:
        ws = load_workspace()
        node = ws.node_by_id(node_id)
        return acl_fields_from_node(node)
    except Exception as exc:
        log.error(
            "acl_fields_for_ingest failed for project %s: %s",
            project_id,
            exc,
            exc_info=True,
        )
        raise AclResolutionError(
            f"Failed to resolve document ACL for project {project_id!r}",
        ) from exc


def principal_may_read_chunk(
    *,
    access_mode: str,
    access_read: str,
    principal: RequestPrincipal | None,
) -> bool:
    mode = (access_mode or ACCESS_MODE_OPEN).strip().lower()
    if mode != ACCESS_MODE_RESTRICTED:
        return True
    if principal is not None and principal.is_platform_admin:
        return True
    if principal is None:
        return False
    allowed = {part.strip() for part in (access_read or "").split(",") if part.strip()}
    if not allowed:
        return False
    keys = {principal.user_id}
    if principal.email:
        keys.add(principal.email)
    return bool(keys.intersection(allowed))


def filter_results_by_document_acl(
    results: list[SearchResult],
    *,
    principal: RequestPrincipal | None = None,
) -> list[SearchResult]:
    """Drop hits the caller is not authorized to read."""
    actor = principal if principal is not None else get_request_principal()
    filtered: list[SearchResult] = []
    for hit in results:
        if principal_may_read_chunk(
            access_mode=hit.access_mode,
            access_read=hit.access_read,
            principal=actor,
        ):
            filtered.append(hit)
    return filtered
