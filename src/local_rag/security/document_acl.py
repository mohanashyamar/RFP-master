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
    return {
        ACCESS_MODE_KEY: ACCESS_MODE_RESTRICTED,
        ACCESS_READ_KEY: ",".join(ordered)[:2048],
    }


def acl_fields_for_ingest() -> dict[str, str]:
    """Resolve ACL metadata for chunks in the active ingest scope."""
    try:
        from local_rag.runtime_config.state import get_request_manifest
        from local_rag.org.storage import resolve_project_org_context
        from local_rag.workspace.loader import load_workspace

        active = get_request_manifest()
        if active is None:
            return {ACCESS_MODE_KEY: ACCESS_MODE_OPEN}
        project_id = str(getattr(active, "project_id", "") or "")
        if not project_id:
            return {ACCESS_MODE_KEY: ACCESS_MODE_OPEN}
        _org_id, node_id = resolve_project_org_context(project_id)
        if not node_id:
            return {ACCESS_MODE_KEY: ACCESS_MODE_OPEN}
        ws = load_workspace()
        node = ws.node_by_id(node_id)
        return acl_fields_from_node(node)
    except Exception:
        return {ACCESS_MODE_KEY: ACCESS_MODE_OPEN}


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
