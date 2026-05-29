"""Per-organization vector store paths and project scope resolution."""

from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path

from local_rag.org.isolation import OrgIsolationError
from local_rag.workspace.loader import load_workspace, workspace_root
from local_rag.workspace.org import node_org_id
from local_rag.workspace.schema import WorkspaceManifest

ORG_VECTOR_PATH_TEMPLATE = "projects/_workspace/orgs/{org_id}/vector_db"
# Used only by migrate CLI (`local_rag.cli` migrate-org), not runtime retrieval.
LEGACY_VECTOR_PATH_TEMPLATE = "projects/{project_id}/vector_db"
_VALID_ORG_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def org_workspace_dir(org_id: str) -> Path:
    validate_org_id_segment(org_id)
    root = (workspace_root() / "orgs").resolve()
    candidate = (root / org_id).resolve()
    if not candidate.is_relative_to(root):
        raise OrgIsolationError(f"Unsafe organization id path: {org_id!r}")
    return candidate


def org_vector_db_path(org_id: str) -> Path:
    return org_workspace_dir(org_id) / "vector_db"


def org_vector_db_path_relative(org_id: str) -> str:
    validate_org_id_segment(org_id)
    return ORG_VECTOR_PATH_TEMPLATE.replace("{org_id}", org_id)


def org_collection_name(org_id: str) -> str:
    validate_org_id_segment(org_id)
    digest = hashlib.sha256(org_id.encode("utf-8")).hexdigest()[:24]
    return f"org_{digest}_kb"


def org_collection_legacy_candidates(org_id: str) -> list[str]:
    validate_org_id_segment(org_id)
    legacy = f"{org_id.replace('-', '_')}_kb"
    primary = org_collection_name(org_id)
    if legacy == primary:
        return []
    return [legacy]


def active_collection_name_candidates(active_collection: str) -> list[str]:
    """Return collection fallback candidates for current org context."""
    from local_rag.org.context import get_active_org_id

    org_id = get_active_org_id()
    if not org_id:
        return [active_collection]
    candidates = [active_collection]
    for legacy in org_collection_legacy_candidates(org_id):
        if legacy not in candidates:
            candidates.append(legacy)
    return candidates


def ensure_org_vector_store(org_id: str) -> Path:
    path = org_vector_db_path(org_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def remove_org_workspace(org_id: str) -> None:
    root = org_workspace_dir(org_id)
    if root.is_dir():
        shutil.rmtree(root, ignore_errors=True)


def structure_node_for_project(
    project_id: str,
    manifest: WorkspaceManifest | None = None,
) -> tuple[str | None, str | None]:
    """Return ``(org_id, structure_node_id)`` for a collection ``project_id``."""
    ws = manifest or load_workspace()
    for node in ws.nodes:
        if node.project_id == project_id:
            oid = node.org_id or node_org_id(node, ws)
            return oid, node.id
    return None, None


def resolve_project_org_context(project_id: str) -> tuple[str | None, str | None]:
    return structure_node_for_project(project_id)


def org_index_block(org_id: str, *, provider: str = "chroma") -> dict[str, str]:
    return {
        "backend": provider,
        "path": org_vector_db_path_relative(org_id),
        "collection": org_collection_name(org_id),
    }


def validate_org_id_segment(org_id: str) -> None:
    value = (org_id or "").strip()
    if not value or not _VALID_ORG_ID.fullmatch(value):
        raise OrgIsolationError(
            "Organization id contains unsupported characters. "
            "Allowed: letters, numbers, hyphen, underscore.",
        )


def require_project_org_id(project_id: str) -> str:
    """Resolve organization for a workspace-linked collection or raise."""
    org_id, _node_id = resolve_project_org_context(project_id)
    if org_id is None:
        from local_rag.org.context import get_active_org_id
        from local_rag.workspace.org import project_ids_for_org

        active_org = get_active_org_id()
        if active_org and project_id in project_ids_for_org(active_org):
            org_id = active_org
    if not org_id:
        raise OrgIsolationError(
            f"Collection {project_id!r} is not linked to an organization. "
            "Link it in the workspace before ingest or search.",
        )
    return org_id


def resolve_vector_index_for_project(
    project_id: str,
    manifest_index: dict | None = None,
) -> dict[str, str]:
    """Return org-unified index block for a workspace-linked collection."""
    org_id = require_project_org_id(project_id)
    index = manifest_index if isinstance(manifest_index, dict) else {}
    ensure_org_vector_store(org_id)
    return org_index_block(org_id, provider=str(index.get("backend", "chroma")))
