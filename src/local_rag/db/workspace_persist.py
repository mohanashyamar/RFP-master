"""Normalized workspace nodes and metadata-stale persistence."""

from __future__ import annotations

import json
from typing import Any

from local_rag.workspace.schema import StructureNode, WorkspaceManifest


def _parse_json_field(value: object) -> dict[str, Any]:
    if isinstance(value, str):
        value = json.loads(value)
    return dict(value) if isinstance(value, dict) else {}


def _row_to_structure_node(row: tuple[Any, ...]) -> StructureNode:
    return StructureNode(
        id=str(row[0]),
        type=str(row[1]),
        display_name=str(row[2] or ""),
        parent_id=str(row[3]) if row[3] else None,
        sort_order=int(row[4] or 0),
        project_id=str(row[5]) if row[5] else None,
        org_id=str(row[6]) if row[6] else None,
        default_tags=_parse_json_field(row[7]),
        permissions=_parse_json_field(row[8]),
    )


def load_nodes(conn: Any) -> list[StructureNode]:
    rows = conn.execute(
        """
        SELECT id, type, display_name, parent_id, sort_order,
               project_id, org_id, default_tags, permissions
        FROM workspace_nodes ORDER BY sort_order, display_name
        """
    ).fetchall()
    return [_row_to_structure_node(row) for row in rows]


def load_stale_project_ids(conn: Any) -> list[str]:
    rows = conn.execute(
        "SELECT project_id FROM metadata_stale_projects ORDER BY project_id"
    ).fetchall()
    return [str(row[0]) for row in rows]


def replace_nodes(conn: Any, nodes: list[StructureNode]) -> None:
    conn.execute("DELETE FROM workspace_nodes")
    for node in nodes:
        conn.execute(
            """
            INSERT INTO workspace_nodes (
                id, type, display_name, parent_id, sort_order,
                project_id, org_id, default_tags, permissions
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
            """,
            (
                node.id,
                node.type,
                node.display_name,
                node.parent_id,
                node.sort_order,
                node.project_id,
                node.org_id,
                json.dumps(node.default_tags),
                json.dumps(node.permissions),
            ),
        )


def replace_stale_projects(conn: Any, project_ids: list[str]) -> None:
    conn.execute("DELETE FROM metadata_stale_projects")
    for project_id in sorted({str(p).strip() for p in project_ids if str(p).strip()}):
        conn.execute(
            "INSERT INTO metadata_stale_projects (project_id) VALUES (%s)",
            (project_id,),
        )


def manifest_to_slim_dict(manifest: WorkspaceManifest) -> dict[str, Any]:
    """Serialize manifest without nodes or stale list (normalized tables)."""
    structure: dict[str, Any] = {}
    if manifest.structure_schema:
        structure["schema"] = dict(manifest.structure_schema)
    out: dict[str, Any] = {
        "schema_version": manifest.schema_version,
        "organization": dict(manifest.organization),
    }
    if structure:
        out["structure"] = structure
    if manifest.organizations:
        out["organizations"] = [o.to_dict() for o in manifest.organizations]
    return out


def attach_normalized_parts(manifest: WorkspaceManifest, conn: Any) -> None:
    manifest.nodes = load_nodes(conn)
    manifest.metadata_stale_projects = load_stale_project_ids(conn)
