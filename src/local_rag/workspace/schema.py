"""Workspace structure schema (organization tree + collection bindings)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Final

SCHEMA_VERSION = 1
STRUCTURE_SCHEMA_VERSION = 3
WORKSPACE_SCHEMA_V2 = 2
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

STORAGE_PROFILE_CATALOG: Final[list[dict[str, str]]] = [
    {
        "id": "local",
        "label": "Store on this server (recommended)",
        "description": "Documents and search indexes live under the projects folder on this machine.",
    },
    {
        "id": "local_custom",
        "label": "Custom folder (IT)",
        "description": "Advanced path overrides via IT manifest panel.",
    },
]


def allowed_child_types(parent_type: str | None) -> frozenset[str]:
    return _CHILD_TYPES.get(parent_type, frozenset())


def new_node_id() -> str:
    return f"node-{uuid.uuid4().hex[:12]}"


def slugify_project_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower().strip())
    slug = slug.strip("-")[:64]
    return slug or "collection"


def slugify_org_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower().strip())
    slug = slug.strip("-")[:48]
    return slug or "org"


@dataclass
class OrganizationRecord:
    id: str
    display_name: str
    storage_profile: str = "local"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "storage_profile": self.storage_profile,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> OrganizationRecord:
        return cls(
            id=str(raw["id"]),
            display_name=str(raw.get("display_name", "")),
            storage_profile=str(raw.get("storage_profile") or "local"),
        )


@dataclass
class StructureNode:
    id: str
    type: str
    display_name: str
    parent_id: str | None = None
    sort_order: int = 0
    project_id: str | None = None
    org_id: str | None = None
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
        if self.org_id:
            out["org_id"] = self.org_id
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
        org_id = str(raw["org_id"]) if raw.get("org_id") else None
        return cls(
            id=str(raw["id"]),
            type=str(raw["type"]),
            display_name=str(raw.get("display_name", "")),
            parent_id=str(raw["parent_id"]) if raw.get("parent_id") else None,
            sort_order=int(raw.get("sort_order", 0)),
            project_id=str(raw["project_id"]) if raw.get("project_id") else None,
            org_id=org_id,
            default_tags={str(k): str(v) for k, v in tags.items() if v} if isinstance(tags, dict) else {},
            permissions=dict(perms) if isinstance(perms, dict) else {},
        )


@dataclass
class WorkspaceManifest:
    schema_version: int = STRUCTURE_SCHEMA_VERSION
    organization: dict[str, Any] = field(default_factory=lambda: {
        "display_name": "My Organization",
        "storage_profile": "local",
    })
    organizations: list[OrganizationRecord] = field(default_factory=list)
    nodes: list[StructureNode] = field(default_factory=list)
    structure_schema: dict[str, Any] | None = None
    metadata_stale_projects: list[str] = field(default_factory=list)
    db_version: int | None = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        structure: dict[str, Any] = {"nodes": [n.to_dict() for n in self.nodes]}
        if self.structure_schema:
            structure["schema"] = dict(self.structure_schema)
        out: dict[str, Any] = {
            "schema_version": self.schema_version,
            "structure": structure,
        }
        if self.organizations:
            out["organizations"] = [o.to_dict() for o in self.organizations]
        out["organization"] = dict(self.organization)
        if self.metadata_stale_projects:
            out["metadata_stale_projects"] = list(self.metadata_stale_projects)
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> WorkspaceManifest:
        structure = raw.get("structure") or {}
        node_list = structure.get("nodes") or []
        nodes = [StructureNode.from_dict(n) for n in node_list if isinstance(n, dict)]
        schema_meta = structure.get("schema")
        structure_schema = dict(schema_meta) if isinstance(schema_meta, dict) else None
        org_list_raw = raw.get("organizations") or []
        organizations = [
            OrganizationRecord.from_dict(o) for o in org_list_raw if isinstance(o, dict)
        ]
        org = dict(raw.get("organization") or {})
        if "storage_profile" not in org:
            org["storage_profile"] = "local"
        version = int(raw.get("schema_version", SCHEMA_VERSION))
        stale_raw = raw.get("metadata_stale_projects") or []
        stale_projects = [str(p) for p in stale_raw if p] if isinstance(stale_raw, list) else []
        manifest = cls(
            schema_version=version,
            organization=org,
            organizations=organizations,
            nodes=nodes,
            structure_schema=structure_schema,
            metadata_stale_projects=stale_projects,
        )
        manifest._sync_legacy_organization()
        return manifest

    def _sync_legacy_organization(self) -> None:
        """Keep legacy organization dict aligned with primary org record."""
        primary = self.primary_organization()
        if primary is not None:
            self.organization = {
                "display_name": primary.display_name,
                "storage_profile": primary.storage_profile,
            }

    def is_multi_org(self) -> bool:
        return self.schema_version >= STRUCTURE_SCHEMA_VERSION or len(self.organizations) > 1

    def primary_organization(self) -> OrganizationRecord | None:
        if self.organizations:
            return self.organizations[0]
        return None

    def organization_by_id(self, org_id: str) -> OrganizationRecord | None:
        for org in self.organizations:
            if org.id == org_id:
                return org
        return None

    def nodes_for_org(self, org_id: str) -> list[StructureNode]:
        return [n for n in self.nodes if n.org_id == org_id]

    def children_of(self, parent_id: str | None, *, org_id: str | None = None) -> list[StructureNode]:
        items = [n for n in self.nodes if n.parent_id == parent_id]
        if org_id is not None:
            items = [n for n in items if n.org_id == org_id]
        return sorted(items, key=lambda n: (n.sort_order, n.display_name.lower()))

    def org_roots(self) -> list[StructureNode]:
        return [n for n in self.nodes if n.parent_id is None and n.type == NODE_ORGANIZATION]

    def org_root(self, org_id: str) -> StructureNode | None:
        for node in self.org_roots():
            if node.org_id == org_id:
                return node
        return None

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

    def root(self, org_id: str | None = None) -> StructureNode | None:
        """Return organization root; defaults to first org when org_id omitted."""
        roots = self.org_roots()
        if not roots:
            return None
        if org_id is not None:
            return self.org_root(org_id)
        return roots[0]
