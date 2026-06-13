"""Assign embedding/rerank models on a project manifest from catalog repo_ids."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from local_rag.project.manifest import ProjectManifest


def set_project_models(
    manifest: ProjectManifest,
    *,
    embedding_model: str | None = None,
    reranker_model: str | None = None,
    chunk_tokens: int | None = None,
    overlap_tokens: int | None = None,
) -> ProjectManifest:
    from local_rag.compatibility.catalog import get_model_spec
    from local_rag.compatibility.inference_provider import resolve_inference_provider
    from local_rag.index.embedding_functions import resolve_embedding_query_family

    if embedding_model:
        embed_spec = get_model_spec(embedding_model)
        manifest.embedding = {
            "provider": resolve_inference_provider(embedding_model),
            "model": embedding_model,
            "family": resolve_embedding_query_family(embedding_model),
            "tier": embed_spec.tier if embed_spec else "curated",
        }
    if reranker_model:
        rerank = dict((manifest.retrieval.get("rerank") or {}))
        rerank["provider"] = resolve_inference_provider(reranker_model)
        rerank["model"] = reranker_model
        manifest.retrieval = {
            **manifest.retrieval,
            "mode": manifest.retrieval.get("mode", "hybrid"),
            "variant_mode": manifest.retrieval.get("variant_mode", "smart"),
            "rerank": rerank,
        }
    if chunk_tokens is not None or overlap_tokens is not None:
        prose = dict((manifest.chunking.get("prose") or {}))
        if chunk_tokens is not None:
            prose["chunk_tokens"] = int(chunk_tokens)
        if overlap_tokens is not None:
            prose["overlap_tokens"] = int(overlap_tokens)
        manifest.chunking = {**manifest.chunking, "prose": prose}
    return manifest
