"""KB project manifest schema v1."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

SCHEMA_VERSION = 1
_PROJECT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def _default_corpus() -> dict[str, Any]:
    return {
        "allowed_extensions": ["pdf", "docx", "pptx", "txt", "md", "html", "xlsx", "xls", "csv", "tsv"],
        "tags": {},
    }


def _default_ingest() -> dict[str, Any]:
    return {
        "enrich_metadata": False,
        "pdf_table_mode": "auto",
    }


def _default_chunking() -> dict[str, Any]:
    return {
        "prose": {"chunk_tokens": 512, "overlap_tokens": 64, "min_chars": 40},
        "tabular": {
            "mode": "tabular",
            "anchor_column": None,
            "anchor_column_index": 0,
            "min_chars": 20,
            "matrix_threshold": 0.5,
            "transposed_threshold": 0.5,
            "pivot_threshold": 0.5,
            "min_shape_confidence": 0.5,
            "group_summary_max_rows": 20,
            "sheet_overrides": {},
            "file_overrides": {},
        },
    }


@dataclass
class ProjectManifest:
    schema_version: int = SCHEMA_VERSION
    project_id: str = ""
    display_name: str = ""
    search_stack: str = "balanced"
    index: dict[str, Any] = field(default_factory=dict)
    corpus: dict[str, Any] = field(default_factory=_default_corpus)
    ingest: dict[str, Any] = field(default_factory=_default_ingest)
    chunking: dict[str, Any] = field(default_factory=_default_chunking)
    embedding: dict[str, Any] = field(default_factory=dict)
    retrieval: dict[str, Any] = field(default_factory=dict)
    generation: dict[str, Any] = field(default_factory=dict)
    index_fingerprint: dict[str, Any] | None = None
    model_locked: bool = False
    security: dict[str, Any] = field(default_factory=lambda: {
        "mcp_local_only": True,
        "db_encryption": False,
    })
    db_version: int | None = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema_version": self.schema_version,
            "project_id": self.project_id,
            "display_name": self.display_name or self.project_id,
            "search_stack": self.search_stack,
            "index": self.index,
            "corpus": self.corpus,
            "ingest": self.ingest,
            "chunking": self.chunking,
            "embedding": self.embedding,
            "retrieval": self.retrieval,
            "generation": self.generation,
            "security": self.security,
        }
        if self.index_fingerprint is not None:
            out["index_fingerprint"] = self.index_fingerprint
        if self.model_locked:
            out["model_locked"] = True
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ProjectManifest:
        return cls(
            schema_version=int(raw.get("schema_version", SCHEMA_VERSION)),
            project_id=str(raw.get("project_id", "")),
            display_name=str(raw.get("display_name", "")),
            search_stack=str(raw.get("search_stack", "balanced")),
            index=dict(raw.get("index") or {}),
            corpus=dict(raw.get("corpus") or _default_corpus()),
            ingest=dict(raw.get("ingest") or _default_ingest()),
            chunking=dict(raw.get("chunking") or _default_chunking()),
            embedding=dict(raw.get("embedding") or {}),
            retrieval=dict(raw.get("retrieval") or {}),
            generation=dict(raw.get("generation") or {}),
            index_fingerprint=dict(raw["index_fingerprint"]) if raw.get("index_fingerprint") else None,
            model_locked=bool(raw.get("model_locked", False)),
            security=dict(raw.get("security") or {"mcp_local_only": True, "db_encryption": False}),
        )

    def merge_stack_slice(self, slice_data: dict[str, Any]) -> None:
        if "search_stack" in slice_data:
            self.search_stack = str(slice_data["search_stack"])
        if "embedding" in slice_data:
            self.embedding = dict(slice_data["embedding"])
        if "retrieval" in slice_data:
            self.retrieval = dict(slice_data["retrieval"])
        if "chunking" in slice_data:
            prose = (slice_data["chunking"].get("prose") or {})
            base_tabular = {
                "mode": "tabular",
                "anchor_column": None,
                "anchor_column_index": 0,
                "matrix_threshold": 0.5,
                "transposed_threshold": 0.5,
                "pivot_threshold": 0.5,
                "min_shape_confidence": 0.5,
                "group_summary_max_rows": 20,
                "sheet_overrides": {},
                "file_overrides": {},
            }
            existing = self.chunking.get("tabular") or {}
            slice_tabular = slice_data["chunking"].get("tabular") or {}
            tabular = {**base_tabular, **existing, **slice_tabular}
            self.chunking = {"prose": dict(prose), "tabular": dict(tabular)}


def is_valid_project_id(project_id: str) -> bool:
    return bool(_PROJECT_ID_RE.match(project_id))


def validate_project_id(project_id: str) -> None:
    if not is_valid_project_id(project_id):
        raise ValueError(
            "project_id must be lowercase alphanumeric with hyphens/underscores (1–64 chars)."
        )


def new_project_manifest(
    project_id: str,
    *,
    display_name: str | None = None,
    search_stack: str | None = None,
    org_id: str | None = None,
) -> ProjectManifest:
    from local_rag.compatibility import apply_stack_to_manifest_slice, default_stack_id

    validate_project_id(project_id)
    stack = search_stack or default_stack_id()
    from local_rag.org.storage import project_index_block, resolve_project_org_context

    resolved_org = org_id
    if not resolved_org:
        resolved_org, _ = resolve_project_org_context(project_id)
    if resolved_org:
        index = project_index_block(resolved_org, project_id)
    else:
        index = {
            "backend": "chroma",
            "tenant": "",
            "database": "",
            "path": f"projects/{project_id}/vector_db",
            "collection": f"{project_id.replace('-', '_')}_kb",
            "bm25_path": f"projects/{project_id}/bm25",
        }
    manifest = ProjectManifest(
        project_id=project_id,
        display_name=display_name or project_id.replace("-", " ").title(),
        search_stack=stack,
        index=index,
    )
    manifest.merge_stack_slice(apply_stack_to_manifest_slice(stack))
    return manifest


def update_index_fingerprint(
    manifest: ProjectManifest,
    *,
    chunk_count: int | None = None,
) -> None:
    from local_rag.compatibility.fingerprint import build_fingerprint_from_manifest

    fp = build_fingerprint_from_manifest(manifest.to_dict())
    if fp is None:
        return
    data = fp.to_dict()
    data["search_stack"] = manifest.search_stack
    rerank = (manifest.retrieval.get("rerank") or {})
    data["reranker_model"] = str(rerank.get("model", ""))
    data["ingested_at"] = datetime.now(timezone.utc).isoformat()
    if chunk_count is not None:
        data["chunk_count"] = chunk_count
    from local_rag.ingest.tabular.schema_version import TABULAR_INDEX_SCHEMA_VERSION

    data["tabular_index_schema_version"] = TABULAR_INDEX_SCHEMA_VERSION
    manifest.index_fingerprint = data
