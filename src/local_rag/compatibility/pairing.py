"""Embedding ↔ reranker pairing rules."""

from __future__ import annotations

from local_rag.compatibility.catalog import get_model_spec
from local_rag.compatibility.types import CompatibilityIssue


def validate_rerank_pairing(embedding_model: str, reranker_model: str) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    embed = get_model_spec(embedding_model)
    if embed is None or embed.role != "embedding":
        return issues
    if not embed.compatible_rerankers:
        return issues
    if reranker_model not in embed.compatible_rerankers:
        issues.append(
            CompatibilityIssue(
                code="RERANK_INCOMPATIBLE",
                severity="warn",
                message=f"Reranker {reranker_model} is not in the curated list for {embedding_model}.",
                remediation="Use a compatible reranker from the selected Search Stack.",
            )
        )
    return issues
