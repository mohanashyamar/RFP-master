"""Validate workspace structure invariants."""

from __future__ import annotations

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.workspace.schema import (
    StructureNode,
    WorkspaceManifest,
)
from local_rag.workspace.structure_floating import is_structure_floating, list_unplaced_nodes
from local_rag.workspace.validator_checks import (
    validate_fixed_node,
    validate_flexible_node,
    validate_roots,
)


def _organization_roots(manifest: WorkspaceManifest) -> list[StructureNode]:
    return [
        n for n in manifest.nodes
        if n.parent_id is None and not is_structure_floating(n)
    ]


def validate_workspace(manifest: WorkspaceManifest) -> list[CompatibilityIssue]:
    """Validate workspace using flexible hierarchy rules (product default)."""
    return _validate_workspace_flexible(manifest)


def validate_workspace_for_org(
    manifest: WorkspaceManifest,
    org_id: str,
) -> list[CompatibilityIssue]:
    """Validate workspace invariants scoped to a single organization (no cross-org leakage)."""
    org_record = manifest.organization_by_id(org_id)
    if org_record is None:
        return []
    scoped_manifest = WorkspaceManifest(
        schema_version=manifest.schema_version,
        organization=org_record.to_dict(),
        organizations=[org_record],
        structure_schema=manifest.structure_schema,
        nodes=manifest.nodes_for_org(org_id),
        metadata_stale_projects=list(manifest.metadata_stale_projects),
    )
    return _validate_workspace_flexible(scoped_manifest)


def _validate_workspace_flexible(manifest: WorkspaceManifest) -> list[CompatibilityIssue]:
    by_id = {n.id: n for n in manifest.nodes}
    roots = _organization_roots(manifest)
    issues = validate_roots(roots, manifest)
    library_types = manifest.library_types()
    seen_project_ids: set[str] = set()
    for node in manifest.nodes:
        node_issues, seen_project_ids = validate_flexible_node(
            node, manifest, by_id, library_types, seen_project_ids,
        )
        issues.extend(node_issues)
    issues.extend(_validate_unplaced_nodes(manifest))
    return issues


def _validate_unplaced_nodes(
    manifest: WorkspaceManifest,
    *,
    org_id: str | None = None,
) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    for node in list_unplaced_nodes(manifest, org_id=org_id):
        issues.append(CompatibilityIssue(
            code="WORKSPACE_UNPLACED_NODE",
            severity="block",
            message=f'"{node.display_name}" is not placed in the hierarchy.',
            remediation=(
                "Connect it under the organization, a division, or a team on the structure "
                "canvas, or delete the node."
            ),
        ))
    return issues


def _validate_workspace_fixed(manifest: WorkspaceManifest) -> list[CompatibilityIssue]:
    by_id = {n.id: n for n in manifest.nodes}
    roots = _organization_roots(manifest)
    issues = validate_roots(roots, manifest)
    seen_project_ids: set[str] = set()
    for node in manifest.nodes:
        node_issues, seen_project_ids = validate_fixed_node(node, by_id, seen_project_ids)
        issues.extend(node_issues)
    return issues


def validate_move(
    manifest: WorkspaceManifest,
    node_id: str,
    new_parent_id: str | None,
) -> list[CompatibilityIssue]:
    from local_rag.workspace.structure_floating import STRUCTURE_FLOATING_TAG
    from local_rag.workspace.structure_rules import can_place_under
    from local_rag.workspace.validator_checks import _has_cycle

    issues: list[CompatibilityIssue] = []
    node = manifest.node_by_id(node_id)
    if node is None:
        return [CompatibilityIssue(
            code="WORKSPACE_NODE_NOT_FOUND",
            severity="block",
            message=f"Node not found: {node_id}",
            remediation="Refresh the structure tree.",
        )]
    if new_parent_id == node_id:
        return [CompatibilityIssue(
            code="WORKSPACE_INVALID_MOVE",
            severity="block",
            message="A node cannot be its own parent.",
            remediation="Choose a different parent.",
        )]
    parent = manifest.node_by_id(new_parent_id) if new_parent_id else None
    if parent is not None:
        from local_rag.workspace.org import node_org_id

        source_org = node_org_id(node, manifest)
        target_org = node_org_id(parent, manifest)
        if source_org and target_org and source_org != target_org:
            return [CompatibilityIssue(
                code="WORKSPACE_CROSS_ORG_MOVE",
                severity="block",
                message="Cannot move a node across organization boundaries.",
                remediation="Choose a parent within the same organization.",
            )]
    parent_type = parent.type if parent else None
    if not can_place_under(manifest, child_type=node.type, parent_type=parent_type):
        return [CompatibilityIssue(
            code="WORKSPACE_INVALID_MOVE",
            severity="block",
            message=f"Cannot place {node.type} under {parent_type or 'root'}.",
            remediation="Drop onto a valid parent node type.",
        )]
    trial_nodes: list[StructureNode] = []
    for n in manifest.nodes:
        if n.id != node_id:
            trial_nodes.append(StructureNode.from_dict(n.to_dict()))
            continue
        trial_tags = dict(node.default_tags)
        if new_parent_id is not None:
            trial_tags.pop(STRUCTURE_FLOATING_TAG, None)
        trial_nodes.append(StructureNode(
            id=node.id,
            type=node.type,
            display_name=node.display_name,
            parent_id=new_parent_id,
            sort_order=node.sort_order,
            project_id=node.project_id,
            org_id=node.org_id,
            default_tags=trial_tags,
        ))
    trial = WorkspaceManifest(
        schema_version=manifest.schema_version,
        organization=dict(manifest.organization),
        organizations=list(manifest.organizations),
        structure_schema=manifest.structure_schema,
        nodes=trial_nodes,
    )
    if _has_cycle(trial, node_id):
        return [CompatibilityIssue(
            code="WORKSPACE_CYCLE",
            severity="block",
            message="This move would create a cycle in the tree.",
            remediation="Choose an ancestor or sibling parent, not a descendant.",
        )]
    issues.extend(_validate_workspace_flexible(trial))
    return issues
