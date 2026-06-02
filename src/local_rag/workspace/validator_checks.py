"""Shared workspace structure validation helpers."""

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
from local_rag.workspace.structure_floating import is_structure_floating
from local_rag.workspace.structure_rules import can_place_under, node_types_for

MAX_TREE_DEPTH = 32


def validate_roots(
    roots: list[StructureNode],
    manifest: WorkspaceManifest | None = None,
) -> list[CompatibilityIssue]:
    if len(roots) == 0:
        if manifest is not None and not manifest.organizations:
            return []
        return [CompatibilityIssue(
            code="WORKSPACE_NO_ROOT",
            severity="block",
            message="Structure has no root node.",
            remediation="Add a root node in the structure block.",
        )]
    multi = manifest is not None and manifest.is_multi_org()
    if multi or len(roots) > 1:
        return _validate_multi_org_roots(roots, manifest)
    if roots[0].type != NODE_ORGANIZATION:
        return [CompatibilityIssue(
            code="WORKSPACE_INVALID_ROOT",
            severity="block",
            message="Root node must be type organization.",
            remediation="Set the root node type to organization.",
        )]
    return []


def _validate_multi_org_roots(
    roots: list[StructureNode],
    manifest: WorkspaceManifest | None,
) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    org_ids: set[str] = set()
    for root in roots:
        if root.type != NODE_ORGANIZATION:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_INVALID_ROOT",
                severity="block",
                message=f"Root node {root.id} must be type organization.",
                remediation="Set the root node type to organization.",
            ))
        if not root.org_id:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_ORG_ID_MISSING",
                severity="block",
                message=f"Organization root {root.id} has no org_id.",
                remediation="Assign org_id on organization nodes.",
            ))
            continue
        if root.org_id in org_ids:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_DUPLICATE_ORG_ROOT",
                severity="block",
                message=f"Duplicate organization root for org_id: {root.org_id}",
                remediation="Use one root per organization.",
            ))
        org_ids.add(root.org_id)
    if manifest is not None and manifest.organizations:
        known = {o.id for o in manifest.organizations}
        missing = org_ids - known
        if missing:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_UNKNOWN_ORG",
                severity="block",
                message=f"Unknown org_id on roots: {', '.join(sorted(missing))}",
                remediation="Add organization metadata for each org_id.",
            ))
        extra_roots = known - org_ids
        if extra_roots:
            issues.append(CompatibilityIssue(
                code="WORKSPACE_ORG_NO_ROOT",
                severity="block",
                message=f"Organizations missing root node: {', '.join(sorted(extra_roots))}",
                remediation="Add an organization root node for each organization.",
            ))
    return issues


def validate_org_boundary(
    node: StructureNode,
    parent: StructureNode | None,
) -> list[CompatibilityIssue]:
    if parent is None or node.org_id is None:
        return []
    if parent.org_id and node.org_id != parent.org_id:
        return [CompatibilityIssue(
            code="WORKSPACE_ORG_BOUNDARY",
            severity="block",
            message=f"Node {node.id} org_id {node.org_id!r} cannot be under parent with org_id {parent.org_id!r}.",
            remediation="Move the node within the same organization.",
        )]
    return []


def validate_flexible_library_node(
    node: StructureNode,
    seen_project_ids: set[str],
) -> tuple[list[CompatibilityIssue], set[str]]:
    issues: list[CompatibilityIssue] = []
    if not node.project_id:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_LIBRARY_NO_PROJECT",
            severity="block",
            message=f"Library node {node.display_name} has no project_id.",
            remediation="Bind the library to a project id.",
        ))
        return issues, seen_project_ids
    if node.project_id in seen_project_ids:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_DUPLICATE_PROJECT",
            severity="block",
            message=f"Duplicate project_id: {node.project_id}",
            remediation="Each library must use a unique project_id.",
        ))
        return issues, seen_project_ids
    seen = set(seen_project_ids)
    seen.add(node.project_id)
    try:
        validate_project_id(node.project_id)
    except ValueError as exc:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_INVALID_PROJECT_ID",
            severity="block",
            message=str(exc),
            remediation="Use lowercase letters, numbers, hyphens, underscores.",
        ))
    return issues, seen


def validate_fixed_collection_node(
    node: StructureNode,
    seen_project_ids: set[str],
) -> tuple[list[CompatibilityIssue], set[str]]:
    issues: list[CompatibilityIssue] = []
    if not node.project_id:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_COLLECTION_NO_PROJECT",
            severity="block",
            message=f"Collection {node.display_name} has no project_id.",
            remediation="Bind the collection to a knowledge base project.",
        ))
        return issues, seen_project_ids
    if node.project_id in seen_project_ids:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_DUPLICATE_PROJECT",
            severity="block",
            message=f"Duplicate project_id: {node.project_id}",
            remediation="Each collection must use a unique project_id.",
        ))
        return issues, seen_project_ids
    seen = set(seen_project_ids)
    seen.add(node.project_id)
    try:
        validate_project_id(node.project_id)
    except ValueError as exc:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_INVALID_PROJECT_ID",
            severity="block",
            message=str(exc),
            remediation="Use lowercase letters, numbers, hyphens, underscores.",
        ))
    return issues, seen


def validate_tree_limits(manifest: WorkspaceManifest, node: StructureNode) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    if _has_cycle(manifest, node.id):
        issues.append(CompatibilityIssue(
            code="WORKSPACE_CYCLE",
            severity="block",
            message=f"Node {node.id} participates in a parent cycle.",
            remediation="Fix parent_id links so the tree is acyclic.",
        ))
    if _node_depth(manifest, node.id) > MAX_TREE_DEPTH:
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


def validate_flexible_node(
    node: StructureNode,
    manifest: WorkspaceManifest,
    by_id: dict[str, StructureNode],
    library_types: frozenset[str],
    seen_project_ids: set[str],
) -> tuple[list[CompatibilityIssue], set[str]]:
    issues: list[CompatibilityIssue] = []
    if node.type not in node_types_for(manifest):
        issues.append(CompatibilityIssue(
            code="WORKSPACE_UNKNOWN_NODE_TYPE",
            severity="block",
            message=f"Unknown node type: {node.type}",
            remediation="Use a type declared in structure.schema.node_types.",
        ))
    if node.parent_id is not None and node.parent_id not in by_id:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_ORPHAN_NODE",
            severity="block",
            message=f"Node {node.id} references missing parent {node.parent_id}.",
            remediation="Fix parent_id or delete the orphan.",
        ))
    parent = by_id.get(node.parent_id) if node.parent_id else None
    parent_type = parent.type if parent else None
    issues.extend(validate_org_boundary(node, parent))
    if node.parent_id is None:
        if node.type != NODE_ORGANIZATION and not is_structure_floating(node):
            issues.append(CompatibilityIssue(
                code="WORKSPACE_INVALID_ROOT_TYPE",
                severity="block",
                message=f"Only organization nodes may be root; found {node.type}.",
                remediation="Connect this node under a parent or remove it.",
            ))
    elif not can_place_under(manifest, child_type=node.type, parent_type=parent_type):
        issues.append(CompatibilityIssue(
            code="WORKSPACE_INVALID_PARENT",
            severity="block",
            message=f"Node type {node.type} cannot be child of {parent_type}.",
            remediation="Move the node to a valid parent.",
        ))
    if node.type in library_types:
        lib_issues, seen_project_ids = validate_flexible_library_node(node, seen_project_ids)
        issues.extend(lib_issues)
    elif node.project_id:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_PROJECT_ON_GROUP",
            severity="warn",
            message=f"Group node {node.id} has project_id set.",
            remediation="Remove project_id from non-library nodes.",
        ))
    issues.extend(validate_tree_limits(manifest, node))
    return issues, seen_project_ids


def validate_fixed_node(
    node: StructureNode,
    by_id: dict[str, StructureNode],
    seen_project_ids: set[str],
) -> tuple[list[CompatibilityIssue], set[str]]:
    issues: list[CompatibilityIssue] = []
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
    issues.extend(validate_org_boundary(node, parent))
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
        coll_issues, seen_project_ids = validate_fixed_collection_node(node, seen_project_ids)
        issues.extend(coll_issues)
    elif node.project_id:
        issues.append(CompatibilityIssue(
            code="WORKSPACE_PROJECT_ON_GROUP",
            severity="warn",
            message=f"Non-collection node {node.id} has project_id set.",
            remediation="Remove project_id from group nodes.",
        ))
    return issues, seen_project_ids
