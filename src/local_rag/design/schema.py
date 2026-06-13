"""RAG Builder design manifests (platform + per-library canvas)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

DESIGN_VERSION = 1
PLATFORM_DESIGN_FILENAME = "platform.design.yaml"
LIBRARY_DESIGN_FILENAME = "library.design.yaml"

BLOCK_VECTOR_STORE = "vector_store"
BLOCK_STRUCTURE = "structure"
BLOCK_EMBEDDING_DEFAULT = "embedding_default"
BLOCK_RERANK_DEFAULT = "rerank_default"
BLOCK_CREDENTIALS = "credentials"
BLOCK_INGEST = "ingest"
BLOCK_CHUNK = "chunk"
BLOCK_ENRICH = "enrich"
BLOCK_INDEX = "index"
BLOCK_RETRIEVE = "retrieve"
BLOCK_GENERATOR = "generator"
BLOCK_CONNECT = "connect"
BLOCK_INHERIT = "inherit_platform"

VECTOR_PROVIDERS = frozenset({"chroma", "qdrant", "pgvector"})
MODEL_SOURCES = frozenset({"offline_catalog", "provider"})


@dataclass
class CanvasNode:
    id: str
    type: str
    position: dict[str, float] = field(default_factory=lambda: {"x": 0, "y": 0})
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "type": self.type, "position": dict(self.position), "data": dict(self.data)}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> CanvasNode:
        pos = raw.get("position") or {}
        return cls(
            id=str(raw["id"]),
            type=str(raw.get("type", "")),
            position={"x": float(pos.get("x", 0)), "y": float(pos.get("y", 0))},
            data=dict(raw.get("data") or {}),
        )


@dataclass
class CanvasEdge:
    id: str
    source: str
    target: str

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "source": self.source, "target": self.target}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> CanvasEdge:
        return cls(id=str(raw["id"]), source=str(raw["source"]), target=str(raw["target"]))


@dataclass
class PlatformDesign:
    design_version: int = DESIGN_VERSION
    canvas_nodes: list[CanvasNode] = field(default_factory=list)
    canvas_edges: list[CanvasEdge] = field(default_factory=list)
    blocks: dict[str, Any] = field(default_factory=dict)
    credentials_refs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "design_version": self.design_version,
            "canvas": {
                "nodes": [n.to_dict() for n in self.canvas_nodes],
                "edges": [e.to_dict() for e in self.canvas_edges],
            },
            "blocks": dict(self.blocks),
            "credentials_refs": list(self.credentials_refs),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> PlatformDesign:
        canvas = raw.get("canvas") or {}
        nodes = [CanvasNode.from_dict(n) for n in (canvas.get("nodes") or []) if isinstance(n, dict)]
        edges = [CanvasEdge.from_dict(e) for e in (canvas.get("edges") or []) if isinstance(e, dict)]
        return cls(
            design_version=int(raw.get("design_version", DESIGN_VERSION)),
            canvas_nodes=nodes,
            canvas_edges=edges,
            blocks=dict(raw.get("blocks") or {}),
            credentials_refs=[str(x) for x in (raw.get("credentials_refs") or [])],
        )


@dataclass
class LibraryDesign:
    design_version: int = DESIGN_VERSION
    project_id: str = ""
    canvas_nodes: list[CanvasNode] = field(default_factory=list)
    canvas_edges: list[CanvasEdge] = field(default_factory=list)
    blocks: dict[str, Any] = field(default_factory=dict)
    overrides: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "design_version": self.design_version,
            "project_id": self.project_id,
            "canvas": {
                "nodes": [n.to_dict() for n in self.canvas_nodes],
                "edges": [e.to_dict() for e in self.canvas_edges],
            },
            "blocks": dict(self.blocks),
            "overrides": dict(self.overrides),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> LibraryDesign:
        canvas = raw.get("canvas") or {}
        nodes = [CanvasNode.from_dict(n) for n in (canvas.get("nodes") or []) if isinstance(n, dict)]
        edges = [CanvasEdge.from_dict(e) for e in (canvas.get("edges") or []) if isinstance(e, dict)]
        return cls(
            design_version=int(raw.get("design_version", DESIGN_VERSION)),
            project_id=str(raw.get("project_id", "")),
            canvas_nodes=nodes,
            canvas_edges=edges,
            blocks=dict(raw.get("blocks") or {}),
            overrides=dict(raw.get("overrides") or {}),
        )


def default_platform_design(org_name: str = "My Organization") -> PlatformDesign:
    """Starter platform design with Chroma + flexible structure schema."""
    from local_rag.db.model_catalog_defaults import default_embedding_repo_id, default_reranker_repo_id
    from local_rag.db.model_catalog_store import is_model_catalog_enabled, list_active_models
    from local_rag.db.model_catalog_types import ModelClass

    if is_model_catalog_enabled():
        embed_rows = list_active_models(model_class=ModelClass.OFFLINE_EMBEDDING)
        rerank_rows = list_active_models(model_class=ModelClass.OFFLINE_RERANKING)
        embed_id = embed_rows[0].repo_id if embed_rows else ""
        rerank_id = rerank_rows[0].repo_id if rerank_rows else ""
    else:
        embed_id = default_embedding_repo_id() or ""
        rerank_id = default_reranker_repo_id() or ""
    return PlatformDesign(
        blocks={
            "vector_store": {
                "provider": "chroma",
                "path_template": "projects/_workspace/orgs/{org_id}/vector_db",
            },
            "structure": {
                "node_types": ["organization", "division", "team", "collection", "library"],
                "library_types": ["collection", "library"],
                "root_type": "organization",
                "nodes": [
                    {
                        "id": "org-root",
                        "type": "organization",
                        "display_name": org_name,
                        "parent_id": None,
                        "sort_order": 0,
                    },
                ],
            },
            "embedding_default": {
                "model_id": embed_id,
                "source": "offline_catalog",
            },
            "rerank_default": {
                "model_id": rerank_id,
                "source": "offline_catalog",
            },
        },
    )
