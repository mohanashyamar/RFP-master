"""Index fingerprint helpers."""

from __future__ import annotations

from typing import Any

from local_rag.compatibility.probe import probe_model
from local_rag.compatibility.types import CompatibilityIssue, IndexFingerprint


def build_fingerprint_from_manifest(manifest: dict[str, Any]) -> IndexFingerprint | None:
    embedding = manifest.get("embedding") or {}
    chunking = manifest.get("chunking") or {}
    prose = chunking.get("prose") or {}
    model = str(embedding.get("model", ""))
    if not model:
        return None
    probe = probe_model(model)
    dims = probe.dimensions
    if dims is None:
        fp = manifest.get("index_fingerprint") or {}
        dims = int(fp.get("dimensions", 0)) if fp.get("dimensions") else 0
    return IndexFingerprint(
        embedding_model=model,
        embedding_provider=str(embedding.get("provider", "local")),
        dimensions=int(dims or 0),
        embedding_family=str(embedding.get("family", probe.embedding_family or "bge")),
        chunk_tokens=int(prose.get("chunk_tokens", 512)),
        overlap_tokens=int(prose.get("overlap_tokens", 64)),
    )


def compare_fingerprints(
    stored: IndexFingerprint | None,
    current: IndexFingerprint,
) -> list[CompatibilityIssue]:
    if stored is None:
        return []
    issues: list[CompatibilityIssue] = []
    if stored.dimensions and current.dimensions and stored.dimensions != current.dimensions:
        issues.append(
            CompatibilityIssue(
                code="DIMENSION_MISMATCH",
                severity="block",
                message=(
                    f"Index was built with {stored.dimensions}-dim vectors; "
                    f"selected model outputs {current.dimensions} dimensions."
                ),
                remediation="Run ingest with clean_first: true",
            )
        )
    elif stored.embedding_model != current.embedding_model:
        issues.append(
            CompatibilityIssue(
                code="REINGEST_REQUIRED",
                severity="warn",
                message="Indexing model changed; re-ingest recommended for best quality.",
                remediation="Run ingest with clean_first: true",
            )
        )
    if (
        stored.chunk_tokens != current.chunk_tokens
        or stored.overlap_tokens != current.overlap_tokens
    ):
        issues.append(
            CompatibilityIssue(
                code="REINGEST_REQUIRED",
                severity="block",
                message="Passage length settings changed after indexing.",
                remediation="Run ingest with clean_first: true",
            )
        )
    return issues
