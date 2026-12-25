"""Helpers for bulk chunk metadata retagging."""

from __future__ import annotations

from typing import Any

from local_rag.ingest.corpus_tags import ALLOWED_CORPUS_TAG_KEYS
from local_rag.workspace.operations import _ancestor_tags
from local_rag.workspace.schema import StructureNode, WorkspaceManifest


def group_projects_by_org(
    project_ids: list[str],
    resolve_org_context,
) -> dict[str, list[tuple[str, str | None]]]:
    by_org: dict[str, list[tuple[str, str | None]]] = {}
    for project_id in project_ids:
        org_id, node_id = resolve_org_context(project_id)
        if not org_id:
            continue
        by_org.setdefault(org_id, []).append((project_id, node_id))
    return by_org


def find_workspace_node(ws: WorkspaceManifest, project_id: str) -> StructureNode | None:
    for node in ws.nodes:
        if node.project_id == project_id:
            return node
    return None


def ancestor_tags_for_project(ws: WorkspaceManifest, node: StructureNode | None) -> dict[str, Any]:
    if node is None:
        return {}
    return _ancestor_tags(ws, node.parent_id)


def build_retagged_metadatas(
    *,
    metas: list[dict[str, Any] | None],
    project_id: str,
    org_id: str,
    node_id: str | None,
    tags: dict[str, Any],
    acl_fields: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    from local_rag.security.document_acl import ACCESS_MODE_KEY, ACCESS_READ_KEY

    new_metas: list[dict[str, Any]] = []
    for meta in metas:
        row = dict(meta or {})
        for key in ALLOWED_CORPUS_TAG_KEYS:
            row.pop(key, None)
        row["project_id"] = project_id
        row["org_id"] = org_id
        if node_id:
            row["structure_node_id"] = node_id
        else:
            row.pop("structure_node_id", None)
        for key, value in tags.items():
            if key not in ALLOWED_CORPUS_TAG_KEYS:
                continue
            if value:
                row[key] = str(value)
        if acl_fields is not None:
            row.pop(ACCESS_MODE_KEY, None)
            row.pop(ACCESS_READ_KEY, None)
            row.update(acl_fields)
        new_metas.append(row)
    return new_metas
