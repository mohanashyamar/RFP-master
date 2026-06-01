"""Compatibility engine types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Severity = Literal["block", "warn"]
UserStatus = Literal["ready", "rebuild_required", "restart_required"]


@dataclass(frozen=True)
class CompatibilityIssue:
    code: str
    severity: Severity
    message: str
    remediation: str


@dataclass(frozen=True)
class ModelSpec:
    id: str
    tier: str
    provider: str
    role: str = "embedding"
    embedding_family: str | None = None
    query_style: str | None = None
    server: str | None = None
    endpoint: str | None = None
    dimensions: int | None = None
    max_input_tokens: int | None = None
    recommended_chunk_tokens: int | None = None
    recommended_overlap_tokens: int | None = None
    rerank_passage_tokens: int | None = None
    compatible_rerankers: tuple[str, ...] = field(default_factory=tuple)
    min_recommended_ram_gb: float | None = None
    block_on_insufficient_hardware: bool = False

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ModelSpec:
        rerankers = raw.get("compatible_rerankers") or []
        return cls(
            id=str(raw["id"]),
            tier=str(raw.get("tier", "curated")),
            provider=str(raw.get("provider", "local")),
            role=str(raw.get("role", "embedding")),
            embedding_family=raw.get("embedding_family"),
            query_style=raw.get("query_style"),
            server=raw.get("server"),
            endpoint=raw.get("endpoint"),
            dimensions=raw.get("dimensions"),
            max_input_tokens=raw.get("max_input_tokens"),
            recommended_chunk_tokens=raw.get("recommended_chunk_tokens"),
            recommended_overlap_tokens=raw.get("recommended_overlap_tokens"),
            rerank_passage_tokens=raw.get("rerank_passage_tokens"),
            compatible_rerankers=tuple(str(r) for r in rerankers),
            min_recommended_ram_gb=raw.get("min_recommended_ram_gb"),
            block_on_insufficient_hardware=bool(raw.get("block_on_insufficient_hardware", False)),
        )


@dataclass(frozen=True)
class SearchStackSpec:
    id: str
    label: str
    description: str
    embedding_model: str
    reranker_model: str
    chunk_tokens: int
    overlap_tokens: int
    min_recommended_ram_gb: float | None = None
    requires_rebuild_on_switch_from: tuple[str, ...] = field(default_factory=tuple)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> SearchStackSpec:
        rebuild_from = raw.get("requires_rebuild_on_switch_from") or []
        return cls(
            id=str(raw["id"]),
            label=str(raw["label"]),
            description=str(raw.get("description", "")),
            embedding_model=str(raw["embedding_model"]),
            reranker_model=str(raw["reranker_model"]),
            chunk_tokens=int(raw["chunk_tokens"]),
            overlap_tokens=int(raw["overlap_tokens"]),
            min_recommended_ram_gb=raw.get("min_recommended_ram_gb"),
            requires_rebuild_on_switch_from=tuple(str(x) for x in rebuild_from),
        )


@dataclass
class IndexFingerprint:
    embedding_model: str
    embedding_provider: str
    dimensions: int
    embedding_family: str
    chunk_tokens: int
    overlap_tokens: int
    ingested_at: str | None = None
    chunk_count: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "embedding_model": self.embedding_model,
            "embedding_provider": self.embedding_provider,
            "dimensions": self.dimensions,
            "embedding_family": self.embedding_family,
            "chunk_tokens": self.chunk_tokens,
            "overlap_tokens": self.overlap_tokens,
            "ingested_at": self.ingested_at,
            "chunk_count": self.chunk_count,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> IndexFingerprint | None:
        if not raw:
            return None
        return cls(
            embedding_model=str(raw.get("embedding_model", "")),
            embedding_provider=str(raw.get("embedding_provider", "local")),
            dimensions=int(raw.get("dimensions", 0)),
            embedding_family=str(raw.get("embedding_family", "bge")),
            chunk_tokens=int(raw.get("chunk_tokens", 512)),
            overlap_tokens=int(raw.get("overlap_tokens", 64)),
            ingested_at=raw.get("ingested_at"),
            chunk_count=raw.get("chunk_count"),
        )
