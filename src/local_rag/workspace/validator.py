"""Validate workspace structure invariants."""

from __future__ import annotations

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.workspace.schema import (
    StructureNode,
    WorkspaceManifest,
)
from local_rag.workspace.validator_checks import (
    validate_fixed_node,
    validate_flexible_node,
    validate_roots,
)


def validate_workspace(manifest: WorkspaceManifest) -> list[CompatibilityIssue]:
    if manifest.is_flexible_structure():
        return _validate_workspace_flexible(manifest)
    return _validate_workspace_fixed(manifest)


def _validate_workspace_flexible(manifest: WorkspaceManifest) -> list[CompatibilityIssue]:
    by_id = {n.id: n for n in manifest.nodes}
    roots = [n for n in manifest.nodes if n.parent_id is None]
    issues = validate_roots(roots, manifest)
    library_types = manifest.library_types()
    seen_project_ids: set[str] = set()
    for node in manifest.nodes:
        node_issues, seen_project_ids = validate_flexible_node(
            node, manifest, by_id, library_types, seen_project_ids,
        )
        issues.extend(node_issues)
    return issues


def _validate_workspace_fixed(manifest: WorkspaceManifest) -> list[CompatibilityIssue]:
    by_id = {n.id: n for n in manifest.nodes}
    roots = [n for n in manifest.nodes if n.parent_id is None]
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
        trial_nodes.append(StructureNode(
            id=node.id,
            type=node.type,
            display_name=node.display_name,
            parent_id=new_parent_id,
            sort_order=node.sort_order,
            project_id=node.project_id,
            org_id=node.org_id,
            default_tags=dict(node.default_tags),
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
    if manifest.is_flexible_structure():
        issues.extend(_validate_workspace_flexible(trial))
    return issues
