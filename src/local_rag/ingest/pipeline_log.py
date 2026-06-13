"""Structured logging for the ingest pipeline (models, index, chunking)."""

from __future__ import annotations

import os
from typing import Any

from local_rag.ingest.dimension_guard import collection_embedding_model
from local_rag.ingest.doc_enricher import is_enrich_metadata_enabled
from local_rag.logger import log
from local_rag.models.routing import resolve_embedding_server_url, resolve_reranker_server_url


def _org_context() -> tuple[str | None, str | None]:
    try:
        from local_rag.org.context import get_active_org_id
    except ImportError:
        return None, None
    org_id = get_active_org_id()
    try:
        from local_rag.project.context import get_active_project_id

        project_id = get_active_project_id()
    except ImportError:
        project_id = None
    return org_id, project_id


def _chroma_target_label(cfg) -> str:
    host = os.getenv("CHROMA_HOST", "").strip() or "localhost"
    port = os.getenv("CHROMA_PORT", "8000").strip()
    tenant = cfg.active_tenant() or "default_tenant"
    database = cfg.active_database() or "default_database"
    return f"Chroma HTTP {host}:{port} tenant={tenant} database={database}"


def _embedding_server_label(model_id: str) -> str:
    from local_rag.providers.inference_backend import (
        COHERE_EMBED_URL,
        JINA_EMBEDDINGS_URL,
        resolve_embedding_backend,
    )

    backend = resolve_embedding_backend()
    if backend == "jina_cloud":
        return f"jina-cloud ({JINA_EMBEDDINGS_URL})"
    if backend == "cohere_cloud":
        return f"cohere-cloud ({COHERE_EMBED_URL})"
    base = resolve_embedding_server_url(model_id)
    if not base:
        return "(not configured — set EMBEDDING_SERVER_URL or cloud BYOK API key)"
    endpoint = os.getenv("EMBEDDING_SERVER_ENDPOINT", "/embed").strip() or "/embed"
    return f"{base.rstrip('/')}{endpoint}"


def _reranker_server_label(model_id: str) -> str:
    from local_rag.providers.inference_backend import (
        COHERE_RERANK_URL,
        JINA_RERANK_URL,
        resolve_reranker_backend,
    )

    backend = resolve_reranker_backend()
    if backend == "jina_cloud":
        return f"jina-cloud ({JINA_RERANK_URL})"
    if backend == "cohere_cloud":
        return f"cohere-cloud ({COHERE_RERANK_URL})"
    base = resolve_reranker_server_url(model_id)
    if not base:
        return "(not configured)"
    endpoint = os.getenv("RERANKER_SERVER_ENDPOINT", "/rerank").strip() or "/rerank"
    return f"{base.rstrip('/')}{endpoint}"


def log_ingest_pipeline_start(
    cfg,
    *,
    clean_first: bool,
    allowed_exts: set[str] | None,
    project_id: str | None = None,
) -> None:
    """Banner: org/project, storage, models, chunking — before staged file work."""
    org_id, active_project = _org_context()
    project_id = project_id or active_project
    log.info("=" * 60)
    log.info("  Knowledge base — document ingestion")
    log.info("  Mode             : %s", "clean rebuild" if clean_first else "incremental")
    if org_id:
        log.info("  Organization     : %s", org_id)
    if project_id:
        log.info("  Library / project  : %s", project_id)
    log.info("  Index              : %s", _chroma_target_label(cfg))
    log.info("  Collection         : %s", cfg.active_collection_name())
    log.info("  BM25 sidecar       : %s", cfg.active_bm25_path())
    log.info("  Embedding model    : %s", cfg.models.embedding_model)
    log.info("  Embedding server   : %s", _embedding_server_label(cfg.models.embedding_model))
    log.info("  Embedding query family: %s", cfg.models.embedding_query_family)
    log.info("  Reranker (search)  : %s", cfg.models.reranker_model)
    log.info("  Reranker server    : %s", _reranker_server_label(cfg.models.reranker_model))
    log.info("  Retrieval preset   : %s", cfg.retrieval.preset)
    log.info("  Chunk size         : %s tokens", cfg.ingest.chunk_size_tokens)
    log.info("  Chunk overlap      : %s tokens", cfg.ingest.chunk_overlap_tokens)
    log.info("  Min chunk chars    : %s", cfg.ingest.min_chunk_chars)
    log.info("  Tabular min chars  : %s", cfg.ingest.tabular_min_chars)
    log.info("  Parent/child rollup: %s", cfg.ingest.parent_child_rollup)
    log.info("  PDF table mode     : %s", cfg.ingest.pdf_table_mode)
    log.info("  Excel mode         : %s", cfg.ingest.excel_markdown_mode)
    log.info("  Ingest batch size  : %s", cfg.ingest.batch_size)
    if allowed_exts:
        log.info("  Format filter      : %s", ", ".join(sorted(allowed_exts)))
    if is_enrich_metadata_enabled():
        enrich_model = (cfg.models.llm_model or "").strip() or "(LLM from env / manifest)"
        log.info("  Doc enrich (LLM)   : enabled — model %s", enrich_model)
    corpus = cfg.ingest.corpus_tags
    if corpus:
        log.info("  Corpus tags        : %s", ", ".join(f"{k}={v}" for k, v in corpus.items()))
    log.info("=" * 60)


def log_step1_embedding_provider(cfg, embedding_fn: Any) -> None:
    """Step 1/5: embedding provider used for document vectors."""
    model_id = cfg.models.embedding_model
    log.info("[1/5] Embedding provider for ingest")
    log.info("      Model            : %s", model_id)
    log.info("      Provider         : HTTP inference (document vectors)")
    log.info("      Endpoint         : %s", _embedding_server_label(model_id))
    fn_name = type(embedding_fn).__name__
    log.info("      Chroma embed fn  : %s", fn_name)
    try:
        dim = embedding_fn.dimension() if hasattr(embedding_fn, "dimension") else None
        if dim is not None:
            log.info("      Vector dimension : %s", dim)
    except Exception as exc:
        log.info("      Vector dimension : (probe skipped: %s)", exc)


def log_step2_collection(
    cfg,
    collection: Any,
    *,
    created: bool = False,
    cleared: bool = False,
) -> None:
    """Step 2/5: Chroma collection opened or created."""
    count = collection.count() if collection is not None else 0
    stored_model = collection_embedding_model(collection) if collection is not None else None
    if cleared:
        log.info("[2/5] Cleared existing collection (clean rebuild)")
    elif created:
        log.info("[2/5] Created new collection — %d chunks", count)
    else:
        log.info("[2/5] Opened existing collection — %d chunks", count)
    log.info("      Collection name  : %s", cfg.active_collection_name())
    log.info("      Index path/mode  : %s", _chroma_target_label(cfg))
    log.info("      Active embed model: %s", cfg.models.embedding_model)
    if stored_model:
        match = "match" if stored_model == cfg.models.embedding_model else "MISMATCH"
        log.info("      Stored embed model: %s (%s)", stored_model, match)
    else:
        log.info("      Stored embed model: (none — will backfill on write if enabled)")
    meta = getattr(collection, "metadata", None) or {}
    space = meta.get("hnsw:space") if isinstance(meta, dict) else None
    if space:
        log.info("      Vector space     : %s", space)


def log_step3_incremental(cfg, file_count: int, *, project_id: str | None = None) -> None:
    """Step 3/5: per-file hash diff and vector upsert."""
    log.info("[3/5] Incremental ingest for %d staged file(s)", file_count)
    if project_id:
        log.info("      Project scope    : %s", project_id)
    log.info("      Embed on write   : %s via HTTP", cfg.models.embedding_model)
    log.info("      Persist batch    : %s chunks/batch", cfg.ingest.batch_size)


def log_step4_chunking(cfg) -> None:
    """Step 4/5: parse and chunk staged files."""
    log.info("[4/5] Parsing and chunking")
    log.info("      Chunk size       : %s tokens", cfg.ingest.chunk_size_tokens)
    log.info("      Chunk overlap    : %s tokens", cfg.ingest.chunk_overlap_tokens)
    log.info("      Parse workers    : %s", cfg.ingest.parse_workers)
    log.info("      PDF tables       : %s", cfg.ingest.pdf_table_mode)
    log.info("      Excel layout     : %s", cfg.ingest.excel_markdown_mode)
    if cfg.ingest.max_chunk_embed_tokens:
        log.info("      Max embed tokens : %s", cfg.ingest.max_chunk_embed_tokens)


def log_step5_summary(stats_added: int, stats_deleted: int, collection: Any, *, dry_run: bool) -> None:
    count = collection.count() if collection is not None and not dry_run else "n/a"
    log.info("[5/5] Incremental summary: +%d chunks, -%d stale", stats_added, stats_deleted)
    if not dry_run:
        log.info("      Collection total : %s chunks", count)


def log_bm25_rebuild_phase(
    cfg,
    *,
    strategy: str,
    added: int,
    deleted: int,
    elapsed_ms: float | None = None,
) -> None:
    """BM25 index rebuild after vector persist (hybrid search sparse leg)."""
    log.info("      BM25 keyword index")
    log.info("      Strategy         : %s", strategy)
    log.info("      Index path         : %s", cfg.active_bm25_path())
    log.info("      Delta (+/- chunks) : +%d / -%d", added, deleted)
    if elapsed_ms is not None:
        log.info("      Elapsed            : %.0f ms", elapsed_ms)


def log_ingest_pipeline_complete(
    stats,
    collection: Any,
    *,
    ingested_at: str,
    cfg,
    bm25_ready: bool,
    bm25_ms: float,
) -> None:
    log.info("")
    log.info("=" * 60)
    log.info("  [DONE]  +%d chunks  |  %d total", stats.added, collection.count())
    log.info("  Chroma target      : %s", _chroma_target_label(cfg))
    log.info("  Collection         : %s", cfg.active_collection_name())
    log.info("  Embedding model    : %s", cfg.models.embedding_model)
    log.info("  Reranker (search)  : %s", cfg.models.reranker_model)
    log.info("  BM25 ready         : %s (%.0f ms)", bm25_ready, bm25_ms)
    log.info("  Ingested at        : %s", ingested_at)
    log.info("=" * 60)
