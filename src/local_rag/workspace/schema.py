"""Workspace structure schema (organization tree + collection bindings)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Final

SCHEMA_VERSION = 1
STRUCTURE_SCHEMA_VERSION = 2
WORKSPACE_DIR_NAME = "_workspace"
WORKSPACE_FILENAME = "workspace.yaml"

NODE_ORGANIZATION = "organization"
NODE_DIVISION = "division"
NODE_TEAM = "team"
NODE_COLLECTION = "collection"

NODE_TYPES: Final[frozenset[str]] = frozenset({
    NODE_ORGANIZATION,
    NODE_DIVISION,
    NODE_TEAM,
    NODE_COLLECTION,
})

_CHILD_TYPES: dict[str | None, frozenset[str]] = {
    None: frozenset({NODE_ORGANIZATION}),
    NODE_ORGANIZATION: frozenset({NODE_DIVISION}),
    NODE_DIVISION: frozenset({NODE_TEAM}),
    NODE_TEAM: frozenset({NODE_COLLECTION}),
    # Sub-collections; flexible workspaces use structure_rules.allowed_child_types_for().
    NODE_COLLECTION: frozenset({NODE_COLLECTION}),
}

STORAGE_PROFILES: Final[frozenset[str]] = frozenset({"local", "local_custom"})


def allowed_child_types(parent_type: str | None) -> frozenset[str]:
    return _CHILD_TYPES.get(parent_type, frozenset())


def new_node_id() -> str:
    return f"node-{uuid.uuid4().hex[:12]}"


def slugify_project_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower().strip())
    slug = slug.strip("-")[:64]
    return slug or "collection"


@dataclass
class StructureNode:
    id: str
    type: str
    display_name: str
    parent_id: str | None = None
    sort_order: int = 0
    project_id: str | None = None
    default_tags: dict[str, str] = field(default_factory=dict)
    permissions: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "type": self.type,
            "display_name": self.display_name,
            "parent_id": self.parent_id,
            "sort_order": self.sort_order,
        }
        if self.project_id:
            out["project_id"] = self.project_id
        if self.default_tags:
            out["default_tags"] = dict(self.default_tags)
        if self.permissions:
            out["permissions"] = dict(self.permissions)
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> StructureNode:
        tags = raw.get("default_tags") or {}
        perms = raw.get("permissions") or {}
        return cls(
            id=str(raw["id"]),
            type=str(raw["type"]),
            display_name=str(raw.get("display_name", "")),
            parent_id=str(raw["parent_id"]) if raw.get("parent_id") else None,
            sort_order=int(raw.get("sort_order", 0)),
            project_id=str(raw["project_id"]) if raw.get("project_id") else None,
            default_tags={str(k): str(v) for k, v in tags.items() if v} if isinstance(tags, dict) else {},
            permissions=dict(perms) if isinstance(perms, dict) else {},
        )


@dataclass
class WorkspaceManifest:
    schema_version: int = SCHEMA_VERSION
    organization: dict[str, Any] = field(default_factory=lambda: {
        "display_name": "My Organization",
        "storage_profile": "local",
    })
    nodes: list[StructureNode] = field(default_factory=list)
    structure_schema: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        structure: dict[str, Any] = {"nodes": [n.to_dict() for n in self.nodes]}
        if self.structure_schema:
            structure["schema"] = dict(self.structure_schema)
        return {
            "schema_version": self.schema_version,
            "organization": dict(self.organization),
            "structure": structure,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> WorkspaceManifest:
        structure = raw.get("structure") or {}
        node_list = structure.get("nodes") or []
        nodes = [StructureNode.from_dict(n) for n in node_list if isinstance(n, dict)]
        schema_meta = structure.get("schema")
        structure_schema = dict(schema_meta) if isinstance(schema_meta, dict) else None
        org = dict(raw.get("organization") or {})
        if "storage_profile" not in org:
            org["storage_profile"] = "local"
        return cls(
            schema_version=int(raw.get("schema_version", SCHEMA_VERSION)),
            organization=org,
            nodes=nodes,
            structure_schema=structure_schema,
        )

    def library_types(self) -> frozenset[str]:
        if self.structure_schema and self.structure_schema.get("library_types"):
            return frozenset(str(t) for t in self.structure_schema["library_types"])
        return frozenset({NODE_COLLECTION})

    def is_flexible_structure(self) -> bool:
        return self.structure_schema is not None and bool(self.structure_schema.get("library_types"))

    def is_library_node(self, node: StructureNode) -> bool:
        return node.type in self.library_types()

    def node_by_id(self, node_id: str) -> StructureNode | None:
        for node in self.nodes:
            if node.id == node_id:
                return node
        return None

    def children_of(self, parent_id: str | None) -> list[StructureNode]:
        items = [n for n in self.nodes if n.parent_id == parent_id]
        return sorted(items, key=lambda n: (n.sort_order, n.display_name.lower()))

    def root(self) -> StructureNode | None:
        roots = self.children_of(None)
        return roots[0] if roots else None
