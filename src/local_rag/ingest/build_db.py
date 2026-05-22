"""
build_db.py
-----------
Document ingestion pipeline: parse → chunk → embed → persist (ChromaDB + BM25).

Primary call path: build_database(files=[...], clean_first=False, formats=[...])
CLI/subprocess fallback: when files=None, reads INGEST_FILES / INGEST_CLEAN_FIRST /
  INGEST_FORMATS env vars (legacy subprocess invocation from IngestPipeline).

Additive mode (default): diffs chunks by content_hash per source — only new/changed
  chunks are embedded. BM25 is rebuilt from the full corpus on every run.
"""

import os
import sys
import hashlib
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from datetime import datetime, timezone

from local_rag.ingest.parse_files import parse_file, SUPPORTED_EXTENSIONS
from local_rag.ingest.content_safety import (
    content_hash,
    log_content_safety_event,
    sanitize_chunk_text,
)
from local_rag.ingest.incremental import apply_incremental_ingest
from local_rag.ingest.corpus_tags import load_corpus_tags
from local_rag.ingest.doc_enricher import enrich_chunk_payloads, is_enrich_metadata_enabled
from local_rag.index.parent_child import cap_parent_text, make_section_id
import chromadb
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    SentenceTransformersTokenTextSplitter,
)

from local_rag import config
from local_rag.ingest.types import IngestResult
from local_rag.inference.hf_offline import configure_hf_offline, hf_model_kwargs
from local_rag.logger import log

configure_hf_offline()
from local_rag.vectorstore import bump_kb_revision_marker

HEADERS_TO_SPLIT_ON = [
    ("#",   "H1"),
    ("##",  "H2"),
    ("###", "H3"),
]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _file_hash(filepath: Path) -> str:
    return hashlib.sha256(filepath.read_bytes()).hexdigest()[:12]


def _build_heading(chunk_meta: dict) -> str:
    parts = [chunk_meta.get("H1", ""), chunk_meta.get("H2", ""), chunk_meta.get("H3", "")]
    return " > ".join(p for p in parts if p).strip()


def _build_embed_text(chunk_text: str, source: str, heading: str) -> str:
    if heading:
        return f"[Source: {source} | Section: {heading}]\n{chunk_text}"
    return f"[Source: {source}]\n{chunk_text}"


def _parse_file_chunks_with_quarantine(filepath_str: str) -> tuple[list[dict], int]:
    """
    Parse and chunk one file in a worker process.
    Returns normalized chunk payloads and quarantined chunk count.
    """
    filepath = Path(filepath_str)
    output: list[dict] = []
    quarantined = 0
    ext = filepath.suffix.lower()
    _excel_legacy = ext in {".xlsx", ".xls"} and config.INGEST_EXCEL_MARKDOWN_MODE in (
        "pandas_gfm", "markitdown",
    )
    is_tabular = ext in {".csv", ".xlsx", ".xls"} and not _excel_legacy

    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=HEADERS_TO_SPLIT_ON,
        strip_headers=False,
    )
    fallback_tokenizer = "sentence-transformers/all-MiniLM-L6-v2"
    _splitter_kw = {"model_kwargs": hf_model_kwargs()}
    try:
        token_splitter = SentenceTransformersTokenTextSplitter(
            model_name=config.EMBEDDING_MODEL,
            chunk_size=config.INGEST_CHUNK_SIZE_TOKENS,
            chunk_overlap=config.INGEST_CHUNK_OVERLAP_TOKENS,
            **_splitter_kw,
        )
    except Exception:
        token_splitter = SentenceTransformersTokenTextSplitter(
            model_name=fallback_tokenizer,
            chunk_size=config.INGEST_CHUNK_SIZE_TOKENS,
            chunk_overlap=config.INGEST_CHUNK_OVERLAP_TOKENS,
            **_splitter_kw,
        )

    ingest_source = "cli:build_db"
    for raw_text, section_meta in parse_file(str(filepath)):
        cleaned_text, safety = sanitize_chunk_text(raw_text)
        if safety.is_suspicious and config.INGEST_QUARANTINE_SUSPICIOUS:
            quarantined += 1
            log_content_safety_event(source=filepath.name, report=safety, action="quarantine")
            log.warning(
                f"  Quarantined 1 chunk from {filepath.name} "
                f"({', '.join(safety.suspicious_hits)})"
            )
            continue
        if safety.is_suspicious:
            log_content_safety_event(source=filepath.name, report=safety, action="sanitize")
            log.warning(
                f"  Suspicious content in {filepath.name} ({', '.join(safety.suspicious_hits)}); sanitized"
            )
        raw_text = cleaned_text
        if is_tabular:
            candidate = raw_text.strip()
            if len(candidate) < config.INGEST_MIN_CHUNK_CHARS:
                continue
            rerank_text = (section_meta.get("rerank_text") or "").strip() or candidate
            output.append({
                "embed_text": candidate,
                "rerank_text": rerank_text[:1500],
                "heading": "",
                "page": section_meta.get("page", 1),
                "total": section_meta.get("total", 1),
                "content_hash": content_hash(candidate),
                "ingest_source": ingest_source,
            })
            continue

        header_docs = header_splitter.split_text(raw_text)
        if not header_docs:
            continue
        use_parent_child = bool(getattr(config, "INGEST_PARENT_CHILD_ROLLUP", True))
        parent_iter = header_docs if use_parent_child else [None]
        for parent_doc in parent_iter:
            if use_parent_child:
                assert parent_doc is not None
                parent_text = parent_doc.page_content.strip()
                if not parent_text:
                    continue
                section_id = make_section_id(filepath.name, parent_text)
                safe_parent = cap_parent_text(parent_text)
                token_chunks = token_splitter.split_documents([parent_doc])
            else:
                token_chunks = token_splitter.split_documents(header_docs)
            for chunk_doc in token_chunks:
                chunk_text = chunk_doc.page_content.strip()
                if not chunk_text or len(chunk_text) < config.INGEST_MIN_CHUNK_CHARS:
                    continue
                heading = _build_heading(chunk_doc.metadata)
                embed_text = _build_embed_text(chunk_text, filepath.name, heading)
                payload: dict = {
                    "embed_text": embed_text,
                    "rerank_text": chunk_text[:1500],
                    "heading": heading,
                    "page": section_meta.get("page", 1),
                    "total": section_meta.get("total", 1),
                    "content_hash": content_hash(embed_text),
                    "ingest_source": ingest_source,
                }
                if use_parent_child:
                    payload["section_id"] = section_id
                    payload["parent_text"] = safe_parent
                output.append(payload)
    return output, quarantined


def _process_file_chunks(filepath_str: str) -> list[dict]:
    """Backward-compatible wrapper returning chunk payloads only."""
    chunks, _quarantined = _parse_file_chunks_with_quarantine(filepath_str)
    return chunks


# ── Main ───────────────────────────────────────────────────────────────────────

def _resolve_ingest_options(
    files: list[str] | None,
    *,
    clean_first: bool,
    formats: list[str] | None,
) -> tuple[list[str], bool, set[str] | None, list[str]]:
    """Return (file_paths, clean_first, allowed_exts, errors)."""
    errors: list[str] = []
    if files is not None:
        file_paths = [str(Path(p).resolve()) for p in files if str(p).strip()]
    else:
        files_env = os.getenv("INGEST_FILES", "").strip()
        if not files_env:
            errors.append("INGEST_FILES is required when no files argument is passed.")
            return [], clean_first, None, errors
        file_paths = [str(Path(p.strip()).resolve()) for p in files_env.split(",") if p.strip()]
        if os.getenv("INGEST_CLEAN_FIRST", "false").lower() == "true":
            clean_first = True
        formats_env = os.getenv("INGEST_FORMATS", "").strip()
        if formats_env and formats is None:
            formats = [e.strip() for e in formats_env.split(",") if e.strip()]
    allowed_exts = (
        {f".{e.strip().lstrip('.')}" for e in formats if e.strip()}
        if formats
        else None
    )
    return file_paths, clean_first, allowed_exts, errors


def build_database(
    files: list[str] | None = None,
    *,
    clean_first: bool = False,
    formats: list[str] | None = None,
    ctx: object | None = None,
    on_progress: object | None = None,
) -> IngestResult:
    started = time.perf_counter()

    def _emit_progress(phase: str, completed: int, total: int) -> None:
        if callable(on_progress):
            on_progress(phase, completed, total)

    file_paths, clean_first, allowed_exts, setup_errors = _resolve_ingest_options(
        files,
        clean_first=clean_first,
        formats=formats,
    )
    if ctx is not None:
        from local_rag.core.config_builder import activate_context_config
        activate_context_config(ctx)
    from local_rag.security.manifest_policy import enforce_manifest_db_encryption
    manifest = getattr(ctx, "manifest", None) if ctx is not None else None
    enforce_manifest_db_encryption(manifest)
    if setup_errors:
        for message in setup_errors:
            log.error(message)
        if files is None:
            raise SystemExit(1)
        return IngestResult(
            added=0,
            deleted=0,
            unchanged=0,
            quarantined=0,
            errors=setup_errors,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )

    log.info("=" * 60)
    log.info("  Knowledge base — document ingestion")
    log.info(f"  Mode             : {'clean rebuild' if clean_first else 'additive'}")
    log.info(f"  Embedding model  : {config.EMBEDDING_MODEL}")
    log.info(f"  Chunk size       : {config.INGEST_CHUNK_SIZE_TOKENS} tokens")
    log.info(f"  Chunk overlap    : {config.INGEST_CHUNK_OVERLAP_TOKENS} tokens")
    if allowed_exts:
        log.info(f"  Format filter    : {', '.join(sorted(allowed_exts))}")
    corpus_tags = load_corpus_tags()
    if corpus_tags:
        log.info(f"  Corpus tags      : {', '.join(f'{k}={v}' for k, v in corpus_tags.items())}")
    if is_enrich_metadata_enabled():
        log.info("  Doc enrich       : INGEST_ENRICH_METADATA=true (LLM tags per file)")
    log.info("=" * 60)

    exts_to_scan = allowed_exts or SUPPORTED_EXTENSIONS
    all_files = [
        Path(p) for p in file_paths
        if Path(p).exists() and Path(p).is_file() and Path(p).suffix.lower() in exts_to_scan
    ]
    log.info(f"  Source           : staging uploads ({len(all_files)} file(s))")

    if not all_files:
        log.warning("No matching files found to ingest.")
        return IngestResult(
            added=0,
            deleted=0,
            unchanged=0,
            quarantined=0,
            errors=[],
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )

    log.info(f"Found {len(all_files)} file(s) to consider.")

    # ── Load embedding model ────────────────────────────────────────────────────
    _emit_progress("load_model", 0, 5)
    log.info("[1/5] Loading embedding model…")
    from local_rag.index.embedding_functions import ChromaEmbeddingFunction
    embedding_fn = ChromaEmbeddingFunction(config.EMBEDDING_MODEL, is_query=False)

    # ── Set up ChromaDB collection ──────────────────────────────────────────────
    client = chromadb.PersistentClient(path=str(config.active_vector_db_path()))

    if clean_first:
        try:
            client.delete_collection(config.active_collection_name())
            log.info("[2/5] Cleared existing collection (clean rebuild).")
        except Exception:
            pass
        collection = client.create_collection(
            name=config.active_collection_name(),
            embedding_function=embedding_fn,
            metadata={"hnsw:space": "cosine"},
        )
    else:
        try:
            collection = client.get_collection(
                name=config.active_collection_name(),
                embedding_function=embedding_fn,
            )
            log.info(
                f"[2/5] Opened existing collection — {collection.count()} chunks."
            )
        except Exception:
            collection = client.create_collection(
                name=config.active_collection_name(),
                embedding_function=embedding_fn,
                metadata={"hnsw:space": "cosine"},
            )
            log.info("[2/5] Created new collection.")

    _emit_progress("collection", 2, 5)
    log.info(f"[3/5] Incremental ingest for {len(all_files)} staged file(s)…")
    ingested_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    from local_rag.db_crypto import collection_add_batch  # noqa: PLC0415

    ingest_batch_size = config.INGEST_BATCH_SIZE

    def _batch_add(coll, embed, ids, docs, metas):
        for i in range(0, len(docs), ingest_batch_size):
            collection_add_batch(
                coll,
                embed,
                ids[i : i + ingest_batch_size],
                docs[i : i + ingest_batch_size],
                metas[i : i + ingest_batch_size],
                batch_size=ingest_batch_size,
            )

    total_added = 0
    total_deleted = 0
    total_unchanged = 0
    total_quarantined = 0
    ingest_errors: list[str] = []
    file_by_path = {str(path): path for path in all_files}
    worker_count = min(len(all_files), config.INGEST_PARSE_WORKERS)

    def _ingest_parsed(filepath: Path, parsed_chunks: list[dict]) -> None:
        nonlocal total_added, total_deleted, total_unchanged
        if parsed_chunks:
            parsed_chunks = enrich_chunk_payloads(filepath, parsed_chunks)
        added, deleted, unchanged = apply_incremental_ingest(
            collection,
            embedding_fn,
            filepath,
            parsed_chunks,
            doc_hash=_file_hash(filepath),
            ingested_at=ingested_at,
            batch_add=_batch_add,
        )
        total_added += added
        total_deleted += deleted
        total_unchanged += unchanged

    _emit_progress("parse", 3, 5)
    log.info(f"[4/5] Parsing and chunking…")
    total_files = len(all_files)
    if worker_count <= 1:
        for file_idx, filepath in enumerate(all_files, start=1):
            _emit_progress("ingest_file", file_idx, total_files)
            try:
                parsed, q_count = _parse_file_chunks_with_quarantine(str(filepath))
                total_quarantined += q_count
                _ingest_parsed(filepath, parsed)
            except Exception as exc:
                message = f"{filepath.name}: {exc}"
                log.error(f"  Failed for {message}")
                ingest_errors.append(message)
    else:
        with ProcessPoolExecutor(max_workers=worker_count) as executor:
            futures = {
                executor.submit(_parse_file_chunks_with_quarantine, str(path)): str(path)
                for path in all_files
            }
            completed_files = 0
            for future in as_completed(futures):
                file_path = futures[future]
                filepath = file_by_path[file_path]
                completed_files += 1
                _emit_progress("ingest_file", completed_files, total_files)
                try:
                    parsed_chunks, q_count = future.result()
                    total_quarantined += q_count
                except Exception as worker_error:
                    message = f"{filepath.name}: {worker_error}"
                    log.error(f"  Worker failed for {message}")
                    ingest_errors.append(message)
                    continue
                try:
                    _ingest_parsed(filepath, parsed_chunks)
                except Exception as exc:
                    message = f"{filepath.name}: {exc}"
                    log.error(f"  Ingest failed for {message}")
                    ingest_errors.append(message)

    if total_added == 0 and total_deleted == 0:
        log.info("      No chunk adds or deletes (all staged content unchanged).")

    log.info(f"[5/5] Incremental summary: +{total_added} chunks, -{total_deleted} stale")
    total = collection.count()
    log.info(f"      Collection now has {total} total chunks.")

    _emit_progress("bm25", 4, 5)
    # ── Rebuild BM25 from complete corpus ───────────────────────────────────────
    _rebuild_bm25(collection)
    _emit_progress("done", 5, 5)

    log.info("")
    log.info("=" * 60)
    log.info(f"  [DONE]  +{total_added} chunks  |  {total} total")
    log.info(f"  Database   : {config.active_vector_db_path()}")
    log.info(f"  Ingested at: {ingested_at}")
    log.info("=" * 60)
    bump_kb_revision_marker()
    if total_quarantined:
        log.info(f"      Quarantined chunks (content safety): {total_quarantined}")
    return IngestResult(
        added=total_added,
        deleted=total_deleted,
        unchanged=total_unchanged,
        quarantined=total_quarantined,
        errors=ingest_errors,
        elapsed_ms=(time.perf_counter() - started) * 1000.0,
    )


def _rebuild_bm25(collection) -> None:
    """Rebuild the BM25 sparse index from the full ChromaDB collection."""
    log.info("      Rebuilding BM25 keyword index from full corpus…")
    from local_rag.index.bm25_store import rebuild_bm25_from_collection
    rebuild_bm25_from_collection(collection)


if __name__ == "__main__":
    build_database()
