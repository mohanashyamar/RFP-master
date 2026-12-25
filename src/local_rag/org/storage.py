"""Per-organization vector store paths and project scope resolution."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError
from local_rag.workspace.loader import load_workspace, workspace_root
from local_rag.workspace.org import node_org_id
from local_rag.workspace.schema import WorkspaceManifest

ORG_VECTOR_PATH_TEMPLATE = "projects/_workspace/orgs/{org_id}/vector_db"
ORG_DEFAULT_DATABASE_SUFFIX = "_db"
_VALID_ORG_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def org_workspace_dir(org_id: str) -> Path:
    validate_org_id_segment(org_id)
    root = (workspace_root() / "orgs").resolve()
    candidate = (root / org_id).resolve()
    if not candidate.is_relative_to(root):
        log.warning("[security] Unsafe org_id rejected org_id=%r", org_id)
        raise OrgIsolationError(f"Unsafe organization id path: {org_id!r}")
    return candidate


def org_vector_db_path(org_id: str) -> Path:
    return org_workspace_dir(org_id) / "vector_db"


def org_vector_db_path_relative(org_id: str) -> str:
    validate_org_id_segment(org_id)
    return ORG_VECTOR_PATH_TEMPLATE.replace("{org_id}", org_id)


def org_tenant(org_id: str) -> str:
    """Chroma tenant name for an organisation (HTTP / RaaS)."""
    validate_org_id_segment(org_id)
    return org_id


def org_database(org_id: str, database_name: str | None = None) -> str:
    """Chroma database name for an organisation (defaults to ``{org_id}_db``)."""
    validate_org_id_segment(org_id)
    if database_name:
        return database_name
    return f"{org_id}{ORG_DEFAULT_DATABASE_SUFFIX}"


def canonical_collection_key(project_id: str) -> str:
    """Canonical collection key used to detect hyphen/underscore collisions (a-b vs a_b)."""
    return project_id.strip().lower().replace("-", "_")


def project_collection_name(project_id: str, *, manifest_collection: str | None = None) -> str:
    """Vector collection name for a project."""
    if manifest_collection and str(manifest_collection).strip():
        return str(manifest_collection).strip()
    return f"{project_id.replace('-', '_')}_kb"


def find_colliding_project_id(project_id: str, existing_project_ids: list[str] | set[str]) -> str | None:
    """Return an existing project_id whose collection name would collide with project_id."""
    target_coll = project_collection_name(project_id).lower()
    for existing in existing_project_ids:
        if not existing or existing == project_id:
            continue
        if project_collection_name(existing).lower() == target_coll:
            return existing
    return None


def assert_no_collection_name_collision(project_id: str, existing_project_ids: list[str] | set[str]) -> None:
    """Raise ValueError if project_id maps to the same collection name as another project."""
    colliding = find_colliding_project_id(project_id, existing_project_ids)
    if colliding is not None:
        coll = project_collection_name(project_id)
        raise ValueError(
            f"Project ID {project_id!r} collides with existing project {colliding!r} "
            f"on vector collection {coll!r}."
        )


def project_bm25_path(org_id: str, project_id: str) -> Path:
    """Filesystem path for this project's BM25 index files."""
    return org_workspace_dir(org_id) / "bm25" / project_id


def project_bm25_path_relative(org_id: str, project_id: str) -> str:
    validate_org_id_segment(org_id)
    return f"projects/_workspace/orgs/{org_id}/bm25/{project_id}"


def project_index_block(
    org_id: str,
    project_id: str,
    *,
    provider: str = "chroma",
    database_name: str | None = None,
    collection_name: str | None = None,
) -> dict[str, str | dict[str, str] | bool]:
    """Index block for a project — org tenant/database, per-project collection and BM25."""
    coll = project_collection_name(project_id, manifest_collection=collection_name)
    block: dict[str, str | dict[str, str] | bool] = {
        "backend": provider,
        "tenant": org_tenant(org_id),
        "database": org_database(org_id, database_name),
        "path": org_vector_db_path_relative(org_id),
        "collection": coll,
        "bm25_path": project_bm25_path_relative(org_id, project_id),
        "org_scoped": True,
    }
    backend = provider.lower()
    from local_rag.db.vector_db_catalog_resolve import resolve_active_vector_db_config

    catalog_row = resolve_active_vector_db_config(org_id)
    if catalog_row is not None:
        backend = catalog_row.db_type.value
        block["backend"] = backend
    if backend == "pgvector":
        table = "kb_chunks"
        if catalog_row is not None:
            table = str(catalog_row.extra_config.get("table") or table)
        block["connection"] = {
            "dsn_env": "PGVECTOR_DSN",
            "table": table,
        }
    elif backend == "qdrant":
        block["connection"] = {
            "url_env": "QDRANT_URL",
        }
    return block


def ensure_org_vector_store(org_id: str) -> Path:
    path = org_vector_db_path(org_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_project_bm25_dir(org_id: str, project_id: str) -> Path:
    path = project_bm25_path(org_id, project_id)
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


def validate_org_id_segment(org_id: str) -> None:
    value = (org_id or "").strip()
    if not value or not _VALID_ORG_ID.fullmatch(value):
        log.warning("[security] Unsafe org_id rejected org_id=%r", org_id)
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
    """Return per-project index block for a workspace-linked collection."""
    org_id = require_project_org_id(project_id)
    index = manifest_index if isinstance(manifest_index, dict) else {}
    ensure_org_vector_store(org_id)
    provider = str(index.get("backend", "chroma"))
    database_name = index.get("database")
    db_name = str(database_name).strip() if database_name else None
    manifest_coll = index.get("collection")
    coll_override = str(manifest_coll).strip() if manifest_coll else None
    return project_index_block(
        org_id,
        project_id,
        provider=provider,
        database_name=db_name,
        collection_name=coll_override,
    )
