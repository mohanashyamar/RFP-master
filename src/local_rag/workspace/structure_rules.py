"""Manifest-aware hierarchy rules for flexible workspace trees."""

from __future__ import annotations

from typing import Any

from local_rag.workspace.schema import (
    NODE_COLLECTION,
    NODE_DIVISION,
    NODE_ORGANIZATION,
    NODE_TEAM,
    NODE_TYPES,
    WorkspaceManifest,
    allowed_child_types,
)

_ADD_LABELS: dict[str, str] = {
    NODE_DIVISION: "Division",
    NODE_TEAM: "Team",
    NODE_COLLECTION: "Collection",
    "library": "Library",
}

# Flexible placement (product default): org/division/team grouping + libraries on org|div|team only.
_FLEX_GROUPING_CHILDREN: dict[str, frozenset[str]] = {
    NODE_ORGANIZATION: frozenset({NODE_DIVISION, NODE_TEAM}),
    NODE_DIVISION: frozenset({NODE_TEAM}),
    NODE_TEAM: frozenset(),
}


def node_types_for(manifest: WorkspaceManifest) -> frozenset[str]:
    schema = manifest.structure_schema or {}
    raw = schema.get("node_types")
    if isinstance(raw, list) and raw:
        return frozenset(str(t) for t in raw)
    return NODE_TYPES


def grouping_types(manifest: WorkspaceManifest) -> frozenset[str]:
    return node_types_for(manifest) - manifest.library_types() - frozenset({NODE_ORGANIZATION})


def allowed_child_types_for(manifest: WorkspaceManifest, parent_type: str | None) -> frozenset[str]:
    if not manifest.is_flexible_structure():
        return allowed_child_types(parent_type)
    library_types = manifest.library_types()
    if parent_type is None:
        return frozenset({NODE_ORGANIZATION})
    if parent_type in library_types:
        return frozenset()
    grouping_children = _FLEX_GROUPING_CHILDREN.get(parent_type, frozenset())
    if parent_type in (NODE_ORGANIZATION, NODE_DIVISION, NODE_TEAM):
        return grouping_children | library_types
    return frozenset()


def allowed_parent_types_for(manifest: WorkspaceManifest, child_type: str) -> frozenset[str | None]:
    if child_type == NODE_ORGANIZATION:
        return frozenset({None})
    parents: set[str | None] = set()
    candidates: list[str | None] = [None, *sorted(node_types_for(manifest))]
    for parent_type in candidates:
        allowed = allowed_child_types_for(manifest, parent_type)
        if child_type not in allowed:
            continue
        if parent_type is None:
            continue
        parents.add(parent_type)
    return frozenset(parents)


def can_place_under(manifest: WorkspaceManifest, *, child_type: str, parent_type: str | None) -> bool:
    return child_type in allowed_child_types_for(manifest, parent_type)


def build_structure_rules(manifest: WorkspaceManifest) -> dict[str, Any]:
    types = sorted(node_types_for(manifest))
    allowed_by_parent: dict[str, list[str]] = {}
    for parent_type in [NODE_ORGANIZATION, *sorted(grouping_types(manifest)), *sorted(manifest.library_types())]:
        allowed_by_parent[parent_type] = sorted(allowed_child_types_for(manifest, parent_type))
    allowed_parents_by_child: dict[str, list[str]] = {}
    for child_type in types:
        if child_type == NODE_ORGANIZATION:
            continue
        allowed_parents_by_child[child_type] = sorted(
            t for t in allowed_parent_types_for(manifest, child_type) if t is not None
        )
    add_options = []
    for child_type in types:
        if child_type == NODE_ORGANIZATION:
            continue
        label = _ADD_LABELS.get(child_type, child_type.replace("_", " ").title())
        add_options.append({
            "type": child_type,
            "label": label,
            "parent_types": allowed_parents_by_child.get(child_type, []),
        })
    return {
        "flexible": manifest.is_flexible_structure(),
        "structure_schema": dict(manifest.structure_schema) if manifest.structure_schema else None,
        "node_types": types,
        "library_types": sorted(manifest.library_types()),
        "allowed_child_types": allowed_by_parent,
        "allowed_parent_types": allowed_parents_by_child,
        "add_options": add_options,
    }
