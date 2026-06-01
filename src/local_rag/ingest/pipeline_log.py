"""Structured logging for the ingest pipeline (models, index, chunking)."""

from __future__ import annotations

import os
from typing import Any

from local_rag.ingest.dimension_guard import collection_embedding_model
from local_rag.ingest.doc_enricher import is_enrich_metadata_enabled
from local_rag.logger import log
from local_rag.models.routing import resolve_embedding_server_url, resolve_reranker_server_url
from local_rag.vectorstore.chroma_client import chroma_http_enabled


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
    if chroma_http_enabled():
        host = os.getenv("CHROMA_HOST", "").strip() or "localhost"
        port = os.getenv("CHROMA_PORT", "8000").strip()
        tenant = cfg.active_tenant() or "default_tenant"
        database = cfg.active_database() or "default_database"
        return f"Chroma HTTP {host}:{port} tenant={tenant} database={database}"
    return f"Chroma local {cfg.active_vector_db_path()}"


def _embedding_server_label(model_id: str) -> str:
    base = resolve_embedding_server_url(model_id)
    if not base:
        return "(not configured — set EMBEDDING_SERVER_URL or catalog server env)"
    endpoint = os.getenv("EMBEDDING_SERVER_ENDPOINT", "/embed").strip() or "/embed"
    return f"{base.rstrip('/')}{endpoint}"


def _reranker_server_label(model_id: str) -> str:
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
    log.info(f"  Mode             : {'clean rebuild' if clean_first else 'incremental'}")
    if org_id:
        log.info(f"  Organization     : {org_id}")
    if project_id:
        log.info(f"  Library / project  : {project_id}")
    log.info(f"  Index              : {_chroma_target_label(cfg)}")
    log.info(f"  Collection         : {cfg.active_collection_name()}")
    log.info(f"  BM25 sidecar       : {cfg.active_bm25_path()}")
    log.info(f"  Embedding model    : {cfg.models.embedding_model}")
    log.info(f"  Embedding server   : {_embedding_server_label(cfg.models.embedding_model)}")
    log.info(f"  Embedding query family: {cfg.models.embedding_query_family}")
    log.info(f"  Reranker (search)  : {cfg.models.reranker_model}")
    log.info(f"  Reranker server    : {_reranker_server_label(cfg.models.reranker_model)}")
    log.info(f"  Retrieval preset   : {cfg.retrieval.preset}")
    log.info(f"  Chunk size         : {cfg.ingest.chunk_size_tokens} tokens")
    log.info(f"  Chunk overlap      : {cfg.ingest.chunk_overlap_tokens} tokens")
    log.info(f"  Min chunk chars    : {cfg.ingest.min_chunk_chars}")
    log.info(f"  Parent/child rollup: {cfg.ingest.parent_child_rollup}")
    log.info(f"  PDF table mode     : {cfg.ingest.pdf_table_mode}")
    log.info(f"  Excel mode         : {cfg.ingest.excel_markdown_mode}")
    log.info(f"  Ingest batch size  : {cfg.ingest.batch_size}")
    if allowed_exts:
        log.info(f"  Format filter      : {', '.join(sorted(allowed_exts))}")
    if is_enrich_metadata_enabled():
        enrich_model = (cfg.models.llm_model or "").strip() or "(LLM from env / manifest)"
        log.info(f"  Doc enrich (LLM)   : enabled — model {enrich_model}")
    corpus = cfg.ingest.corpus_tags
    if corpus:
        log.info(f"  Corpus tags        : {', '.join(f'{k}={v}' for k, v in corpus.items())}")
    log.info("=" * 60)


def log_step1_embedding_provider(cfg, embedding_fn: Any) -> None:
    """Step 1/5: embedding provider used for document vectors."""
    model_id = cfg.models.embedding_model
    log.info("[1/5] Embedding provider for ingest")
    log.info(f"      Model            : {model_id}")
    log.info("      Provider         : HTTP inference (document vectors)")
    log.info(f"      Endpoint         : {_embedding_server_label(model_id)}")
    fn_name = type(embedding_fn).__name__
    log.info(f"      Chroma embed fn  : {fn_name}")
    try:
        dim = embedding_fn.dimension() if hasattr(embedding_fn, "dimension") else None
        if dim is not None:
            log.info(f"      Vector dimension : {dim}")
    except Exception as exc:
        log.info(f"      Vector dimension : (probe skipped: {exc})")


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
        log.info(f"[2/5] Created new collection — {count} chunks")
    else:
        log.info(f"[2/5] Opened existing collection — {count} chunks")
    log.info(f"      Collection name  : {cfg.active_collection_name()}")
    log.info(f"      Index path/mode  : {_chroma_target_label(cfg)}")
    log.info(f"      Active embed model: {cfg.models.embedding_model}")
    if stored_model:
        match = "match" if stored_model == cfg.models.embedding_model else "MISMATCH"
        log.info(f"      Stored embed model: {stored_model} ({match})")
    else:
        log.info("      Stored embed model: (none — will backfill on write if enabled)")
    meta = getattr(collection, "metadata", None) or {}
    space = meta.get("hnsw:space") if isinstance(meta, dict) else None
    if space:
        log.info(f"      Vector space     : {space}")


def log_step3_incremental(cfg, file_count: int, *, project_id: str | None = None) -> None:
    """Step 3/5: per-file hash diff and vector upsert."""
    log.info(f"[3/5] Incremental ingest for {file_count} staged file(s)")
    if project_id:
        log.info(f"      Project scope    : {project_id}")
    log.info(f"      Embed on write   : {cfg.models.embedding_model} via HTTP")
    log.info(f"      Persist batch    : {cfg.ingest.batch_size} chunks/batch")


def log_step4_chunking(cfg) -> None:
    """Step 4/5: parse and chunk staged files."""
    log.info("[4/5] Parsing and chunking")
    log.info(f"      Chunk size       : {cfg.ingest.chunk_size_tokens} tokens")
    log.info(f"      Chunk overlap    : {cfg.ingest.chunk_overlap_tokens} tokens")
    log.info(f"      Parse workers    : {cfg.ingest.parse_workers}")
    log.info(f"      PDF tables       : {cfg.ingest.pdf_table_mode}")
    log.info(f"      Excel layout     : {cfg.ingest.excel_markdown_mode}")
    if cfg.ingest.max_chunk_embed_tokens:
        log.info(f"      Max embed tokens : {cfg.ingest.max_chunk_embed_tokens}")


def log_step5_summary(stats_added: int, stats_deleted: int, collection: Any, *, dry_run: bool) -> None:
    count = collection.count() if collection is not None and not dry_run else "n/a"
    log.info(f"[5/5] Incremental summary: +{stats_added} chunks, -{stats_deleted} stale")
    if not dry_run:
        log.info(f"      Collection total : {count} chunks")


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
    log.info(f"      Strategy         : {strategy}")
    log.info(f"      Index path         : {cfg.active_bm25_path()}")
    log.info(f"      Delta (+/- chunks) : +{added} / -{deleted}")
    if elapsed_ms is not None:
        log.info(f"      Elapsed            : {elapsed_ms:.0f} ms")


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
    log.info(f"  [DONE]  +{stats.added} chunks  |  {collection.count()} total")
    log.info(f"  Database           : {cfg.active_vector_db_path()}")
    log.info(f"  Collection         : {cfg.active_collection_name()}")
    log.info(f"  Embedding model    : {cfg.models.embedding_model}")
    log.info(f"  Reranker (search)  : {cfg.models.reranker_model}")
    log.info(f"  BM25 ready         : {bm25_ready} ({bm25_ms:.0f} ms)")
    log.info(f"  Ingested at        : {ingested_at}")
    log.info("=" * 60)
