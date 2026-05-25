"""Banner and source-file helpers for build_database."""

from __future__ import annotations

from pathlib import Path

from local_rag.ingest.corpus_tags import load_corpus_tags
from local_rag.ingest.doc_enricher import is_enrich_metadata_enabled
from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
from local_rag.ingest.types import IngestResult
from local_rag.logger import log


def log_ingest_banner(*, clean_first: bool, allowed_exts: set[str] | None) -> None:
    log.info("=" * 60)
    log.info("  Knowledge base — document ingestion")
    log.info(f"  Mode             : {'clean rebuild' if clean_first else 'additive'}")
    from local_rag.runtime_config.access import active_rag_config

    cfg = active_rag_config()
    log.info(f"  Embedding model  : {cfg.models.embedding_model}")
    log.info(f"  Chunk size       : {cfg.ingest.chunk_size_tokens} tokens")
    log.info(f"  Chunk overlap    : {cfg.ingest.chunk_overlap_tokens} tokens")
    if allowed_exts:
        log.info(f"  Format filter    : {', '.join(sorted(allowed_exts))}")
    corpus_tags = load_corpus_tags()
    if corpus_tags:
        log.info(f"  Corpus tags      : {', '.join(f'{k}={v}' for k, v in corpus_tags.items())}")
    if is_enrich_metadata_enabled():
        log.info("  Doc enrich       : INGEST_ENRICH_METADATA=true (LLM tags per file)")
    log.info("=" * 60)


def collect_source_files(
    file_paths: list[str],
    allowed_exts: set[str] | None,
) -> list[Path]:
    exts_to_scan = allowed_exts or SUPPORTED_EXTENSIONS
    return [
        Path(path)
        for path in file_paths
        if Path(path).exists()
        and Path(path).is_file()
        and Path(path).suffix.lower() in exts_to_scan
    ]


def empty_ingest_result(*, elapsed_ms: float) -> IngestResult:
    return IngestResult(
        added=0,
        deleted=0,
        unchanged=0,
        quarantined=0,
        errors=[],
        elapsed_ms=elapsed_ms,
    )
