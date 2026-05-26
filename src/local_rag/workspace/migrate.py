"""Bootstrap workspace.yaml from legacy flat projects."""

from __future__ import annotations

from local_rag.project.loader import list_projects, load_manifest
from local_rag.project.manifest import ProjectManifest
from local_rag.workspace.schema import (
    NODE_COLLECTION,
    NODE_DIVISION,
    NODE_ORGANIZATION,
    NODE_TEAM,
    STRUCTURE_SCHEMA_VERSION,
    OrganizationRecord,
    StructureNode,
    WorkspaceManifest,
    new_node_id,
)

DEFAULT_ORG_ID = "default"

DEFAULT_STRUCTURE_SCHEMA = {
    "node_types": [NODE_ORGANIZATION, NODE_DIVISION, NODE_TEAM, NODE_COLLECTION],
    "library_types": [NODE_COLLECTION, "library"],
    "root_type": NODE_ORGANIZATION,
}


def adopt_legacy_projects(org_display_name: str = "My Organization") -> WorkspaceManifest:
    """Build a workspace tree with one collection leaf per existing kb.project."""
    org_id = DEFAULT_ORG_ID
    root_id = new_node_id()
    div_id = new_node_id()
    team_id = new_node_id()
    nodes: list[StructureNode] = [
        StructureNode(
            id=root_id,
            type=NODE_ORGANIZATION,
            display_name=org_display_name,
            parent_id=None,
            sort_order=0,
            org_id=org_id,
        ),
        StructureNode(
            id=div_id,
            type=NODE_DIVISION,
            display_name="General",
            parent_id=root_id,
            sort_order=0,
            org_id=org_id,
        ),
    ]
    nodes.append(StructureNode(
        id=team_id,
        type=NODE_TEAM,
        display_name="Default",
        parent_id=div_id,
        sort_order=0,
        org_id=org_id,
    ))

    for idx, project_id in enumerate(list_projects()):
        manifest = load_manifest(project_id)
        display = manifest.display_name if manifest else project_id
        nodes.append(StructureNode(
            id=new_node_id(),
            type=NODE_COLLECTION,
            display_name=display,
            parent_id=team_id,
            sort_order=idx,
            project_id=project_id,
            org_id=org_id,
            default_tags=_tags_from_manifest(manifest),
        ))

    return WorkspaceManifest(
        schema_version=STRUCTURE_SCHEMA_VERSION,
        organization={"display_name": org_display_name, "storage_profile": "local"},
        organizations=[
            OrganizationRecord(
                id=org_id,
                display_name=org_display_name,
                storage_profile="local",
            ),
        ],
        nodes=nodes,
        structure_schema=dict(DEFAULT_STRUCTURE_SCHEMA),
    )


def _tags_from_manifest(manifest: ProjectManifest | None) -> dict[str, str]:
    if manifest is None:
        return {}
    raw = (manifest.corpus or {}).get("tags") or {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if v}
