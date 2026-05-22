"""Validate workspace structure invariants."""

from __future__ import annotations

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.project.manifest import validate_project_id
from local_rag.workspace.schema import (
    NODE_COLLECTION,
    NODE_ORGANIZATION,
    NODE_TYPES,
    StructureNode,
    WorkspaceManifest,
    allowed_child_types,
)

MAX_TREE_DEPTH = 32


def validate_workspace(manifest: WorkspaceManifest) -> list[CompatibilityIssue]:
    if manifest.is_flexible_structure():
        return _validate_workspace_flexible(manifest)
    return _validate_workspace_fixed(manifest)


def _validate_workspace_flexible(manifest: WorkspaceManifest) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    nodes = manifest.nodes
    by_id = {n.id: n for n in nodes}
    library_types = manifest.library_types()
    roots = [n for n in nodes if n.parent_id is None]
    if len(roots) == 0:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_NO_ROOT",
            severity="block",
            message="Structure has no root node.",
            remediation="Add a root node in the structure block.",
        ))
    elif len(roots) > 1:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_MULTIPLE_ROOTS",
            severity="block",
            message="Structure has more than one root node.",
            remediation="Keep a single root node.",
        ))
    seen_project_ids: set[str] = set()
    for node in nodes:
        if node.parent_id is not None and node.parent_id not in by_id:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_ORPHAN_NODE",
                severity="block",
                message=f"Node {node.id} references missing parent {node.parent_id}.",
                remediation="Fix parent_id or delete the orphan.",
            ))
        if node.type in library_types:
            if not node.project_id:
                issues.append(CompatibilityIssue(
                    code="WORKSPACE_LIBRARY_NO_PROJECT",
                    severity="block",
                    message=f"Library node {node.display_name} has no project_id.",
                    remediation="Bind the library to a project id.",
                ))
            elif node.project_id in seen_project_ids:
                issues.append(CompatibilityIssue(
                    code="WORKSPACE_DUPLICATE_PROJECT",
                    severity="block",
                    message=f"Duplicate project_id: {node.project_id}",
                    remediation="Each library must use a unique project_id.",
                ))
            else:
                seen_project_ids.add(node.project_id)
                try:
                    validate_project_id(node.project_id)
                except ValueError as exc:
                    issues.append(CompatibilityIssue(
                        code="WORKSPACE_INVALID_PROJECT_ID",
                        severity="block",
                        message=str(exc),
                        remediation="Use lowercase letters, numbers, hyphens, underscores.",
                    ))
        elif node.project_id:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_PROJECT_ON_GROUP",
                severity="warn",
                message=f"Group node {node.id} has project_id set.",
                remediation="Remove project_id from non-library nodes.",
            ))
        if _has_cycle(manifest, node.id):
            issues.append(CompatibilityIssue(
                code="WORKSPACE_CYCLE",
                severity="block",
                message=f"Node {node.id} participates in a parent cycle.",
                remediation="Fix parent_id links so the tree is acyclic.",
            ))
        depth = _node_depth(manifest, node.id)
        if depth > MAX_TREE_DEPTH:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_MAX_DEPTH",
                severity="block",
                message=f"Node {node.id} exceeds max depth {MAX_TREE_DEPTH}.",
                remediation="Flatten the structure or move collections higher.",
            ))
    return issues


def _node_depth(manifest: WorkspaceManifest, node_id: str) -> int:
    by_id = {n.id: n for n in manifest.nodes}
    depth = 0
    current: str | None = node_id
    visited: set[str] = set()
    while current is not None:
        if current in visited:
            return MAX_TREE_DEPTH + 1
        visited.add(current)
        depth += 1
        if depth > MAX_TREE_DEPTH + 1:
            return depth
        node = by_id.get(current)
        current = node.parent_id if node else None
    return depth


def _validate_workspace_fixed(manifest: WorkspaceManifest) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    nodes = manifest.nodes
    by_id = {n.id: n for n in nodes}
    roots = [n for n in nodes if n.parent_id is None]

    if len(roots) == 0:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_NO_ROOT",
            severity="block",
            message="Structure has no organization root.",
            remediation="Add an organization node or run workspace migration.",
        ))
    elif len(roots) > 1:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_MULTIPLE_ROOTS",
            severity="block",
            message="Structure has more than one root node.",
            remediation="Keep a single organization root.",
        ))
    elif roots[0].type != NODE_ORGANIZATION:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_INVALID_ROOT",
            severity="block",
            message="Root node must be type organization.",
            remediation="Set the root node type to organization.",
        ))

    seen_project_ids: set[str] = set()
    for node in nodes:
        if node.type not in NODE_TYPES:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_UNKNOWN_NODE_TYPE",
                severity="block",
                message=f"Unknown node type: {node.type}",
                remediation=f"Use one of: {', '.join(sorted(NODE_TYPES))}.",
            ))
        if node.parent_id is not None and node.parent_id not in by_id:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_ORPHAN_NODE",
                severity="block",
                message=f"Node {node.id} references missing parent {node.parent_id}.",
                remediation="Fix parent_id or delete the orphan node.",
            ))
        parent = by_id.get(node.parent_id) if node.parent_id else None
        parent_type = parent.type if parent else None
        allowed = allowed_child_types(parent_type)
        if node.parent_id is None:
            if node.type != NODE_ORGANIZATION:
                issues.append(CompatibilityIssue(
                    code="WORKSPACE_INVALID_ROOT_TYPE",
                    severity="block",
                    message=f"Only organization nodes may be root; found {node.type}.",
                    remediation="Move this node under the organization root.",
                ))
        elif node.type not in allowed:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_INVALID_PARENT",
                severity="block",
                message=f"Node type {node.type} cannot be child of {parent_type}.",
                remediation="Move the node to a valid parent.",
            ))
        if node.type == NODE_COLLECTION:
            if not node.project_id:
                issues.append(CompatibilityIssue(
                    code="WORKSPACE_COLLECTION_NO_PROJECT",
                    severity="block",
                    message=f"Collection {node.display_name} has no project_id.",
                    remediation="Bind the collection to a knowledge base project.",
                ))
            else:
                if node.project_id in seen_project_ids:
                    issues.append(CompatibilityIssue(
                        code="WORKSPACE_DUPLICATE_PROJECT",
                        severity="block",
                        message=f"Duplicate project_id: {node.project_id}",
                        remediation="Each collection must use a unique project_id.",
                    ))
                seen_project_ids.add(node.project_id)
                try:
                    validate_project_id(node.project_id)
                except ValueError as exc:
                    issues.append(CompatibilityIssue(
                        code="WORKSPACE_INVALID_PROJECT_ID",
                        severity="block",
                        message=str(exc),
                        remediation="Use lowercase letters, numbers, hyphens, underscores.",
                    ))
        elif node.project_id:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_PROJECT_ON_GROUP",
                severity="warn",
                message=f"Non-collection node {node.id} has project_id set.",
                remediation="Remove project_id from group nodes.",
            ))

    return issues


def _has_cycle(manifest: WorkspaceManifest, start_id: str) -> bool:
    by_id = {n.id: n for n in manifest.nodes}
    visited: set[str] = set()
    current: str | None = start_id
    while current is not None:
        if current in visited:
            return True
        visited.add(current)
        parent = by_id.get(current)
        current = parent.parent_id if parent else None
    return False


def validate_move(
    manifest: WorkspaceManifest,
    node_id: str,
    new_parent_id: str | None,
) -> list[CompatibilityIssue]:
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
    if not manifest.is_flexible_structure():
        parent = manifest.node_by_id(new_parent_id) if new_parent_id else None
        parent_type = parent.type if parent else None
        if node.type not in allowed_child_types(parent_type):
            return [CompatibilityIssue(
                code="WORKSPACE_INVALID_MOVE",
                severity="block",
                message=f"Cannot place {node.type} under {parent_type or 'root'}.",
                remediation="Drop onto a valid parent node type.",
            )]
    trial = WorkspaceManifest(
        organization=manifest.organization,
        structure_schema=manifest.structure_schema,
        nodes=[
            StructureNode.from_dict(n.to_dict()) if n.id != node_id else StructureNode(
                id=node.id,
                type=node.type,
                display_name=node.display_name,
                parent_id=new_parent_id,
                sort_order=node.sort_order,
                project_id=node.project_id,
                default_tags=dict(node.default_tags),
            )
            for n in manifest.nodes
        ],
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
