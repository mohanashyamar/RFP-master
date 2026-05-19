"""
build_db.py (v4)
----------------
Document ingestion pipeline for the temporary upload staging flow.

Behaviour
---------
  Source of truth: INGEST_FILES environment variable (comma-separated paths)
  passed by the API ingestion route.

  Additive mode (default): Parses every staged file and diffs chunks by
    content_hash per source (incremental). Only new/changed chunks are embedded.
    BM25 is rebuilt from the complete corpus every run.

  Clean rebuild: Set env INGEST_CLEAN_FIRST=true.
  Format filter: Set env INGEST_FORMATS=pdf,docx,xlsx (comma-separated).
"""

import os
import sys
import hashlib
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from datetime import datetime, timezone

from local_rag.ingest.parse_files import parse_file, SUPPORTED_EXTENSIONS
from local_rag.ingest.content_safety import content_hash, sanitize_chunk_text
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
from local_rag.inference.hf_offline import configure_hf_offline, hf_model_kwargs
from local_rag.logger import log

configure_hf_offline()
from local_rag.vectorstore import bump_kb_revision_marker

BATCH_SIZE = config.INGEST_BATCH_SIZE

HEADERS_TO_SPLIT_ON = [
    ("#",   "H1"),
    ("##",  "H2"),
    ("###", "H3"),
]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _file_hash(filepath: Path) -> str:
    return hashlib.md5(filepath.read_bytes()).hexdigest()[:12]


def _build_heading(chunk_meta: dict) -> str:
    parts = [chunk_meta.get("H1", ""), chunk_meta.get("H2", ""), chunk_meta.get("H3", "")]
    return " > ".join(p for p in parts if p).strip()


def _build_embed_text(chunk_text: str, source: str, heading: str) -> str:
    if heading:
        return f"[Source: {source} | Section: {heading}]\n{chunk_text}"
    return f"[Source: {source}]\n{chunk_text}"


def _process_file_chunks(filepath_str: str) -> list[dict]:
    """
    Parse and chunk one file in a worker process.
    Returns normalized chunk payloads ready for embedding/store.
    """
    filepath = Path(filepath_str)
    output: list[dict] = []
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
            log.warning(
                f"  Quarantined 1 chunk from {filepath.name} "
                f"({', '.join(safety.suspicious_hits)})"
            )
            continue
        if safety.is_suspicious:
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
    return output


# ── Main ───────────────────────────────────────────────────────────────────────

def build_database():
    # ── Read run-time options from environment ──────────────────────────────────
    clean_first  = os.getenv("INGEST_CLEAN_FIRST", "false").lower() == "true"
    formats_env  = os.getenv("INGEST_FORMATS", "").strip()
    files_env    = os.getenv("INGEST_FILES",   "").strip()   # explicit file list from UI upload

    allowed_exts = (
        {f".{e.strip().lstrip('.')}" for e in formats_env.split(",") if e.strip()}
        if formats_env else None   # None = all supported formats
    )

    log.info("=" * 60)
    log.info("  RFP Knowledge Base — Document Ingestion")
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

    # ── Discover source files ───────────────────────────────────────────────────
    # Strict mode: ingest ONLY the staged files explicitly passed by API.
    if not files_env.strip():
        log.error("INGEST_FILES is required in strict temporary-upload mode.")
        log.error("No folder scan fallback is allowed. Upload files first via /api/ingest/upload.")
        raise SystemExit(1)

    exts_to_scan = allowed_exts or SUPPORTED_EXTENSIONS
    all_files = [
        Path(p.strip()) for p in files_env.split(",") if p.strip()
    ]
    all_files = [
        f for f in all_files
        if f.exists() and f.is_file() and f.suffix.lower() in exts_to_scan
    ]
    log.info(f"  Source           : staging uploads ({len(all_files)} file(s))")

    if not all_files:
        log.warning("No matching files found to ingest.")
        return

    log.info(f"Found {len(all_files)} file(s) to consider.")

    # ── Load embedding model ────────────────────────────────────────────────────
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

    log.info(f"[3/5] Incremental ingest for {len(all_files)} staged file(s)…")
    ingested_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    from local_rag.db_crypto import collection_add_batch  # noqa: PLC0415

    def _batch_add(coll, embed, ids, docs, metas):
        for i in range(0, len(docs), BATCH_SIZE):
            collection_add_batch(
                coll,
                embed,
                ids[i : i + BATCH_SIZE],
                docs[i : i + BATCH_SIZE],
                metas[i : i + BATCH_SIZE],
                batch_size=BATCH_SIZE,
            )

    total_added = 0
    total_deleted = 0
    file_by_path = {str(path): path for path in all_files}
    worker_count = min(len(all_files), config.INGEST_PARSE_WORKERS)

    def _ingest_parsed(filepath: Path, parsed_chunks: list[dict]) -> None:
        nonlocal total_added, total_deleted
        if parsed_chunks:
            parsed_chunks = enrich_chunk_payloads(filepath, parsed_chunks)
        added, deleted, _unchanged = apply_incremental_ingest(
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

    log.info(f"[4/5] Parsing and chunking…")
    if worker_count <= 1:
        for filepath in all_files:
            _ingest_parsed(filepath, _process_file_chunks(str(filepath)))
    else:
        with ProcessPoolExecutor(max_workers=worker_count) as executor:
            futures = {
                executor.submit(_process_file_chunks, str(path)): str(path)
                for path in all_files
            }
            for future in as_completed(futures):
                file_path = futures[future]
                filepath = file_by_path[file_path]
                try:
                    parsed_chunks = future.result()
                except Exception as worker_error:
                    log.error(f"  Worker failed for {filepath.name}: {worker_error}")
                    continue
                _ingest_parsed(filepath, parsed_chunks)

    if total_added == 0 and total_deleted == 0:
        log.info("      No chunk adds or deletes (all staged content unchanged).")

    log.info(f"[5/5] Incremental summary: +{total_added} chunks, -{total_deleted} stale")
    total = collection.count()
    log.info(f"      Collection now has {total} total chunks.")

    # ── Rebuild BM25 from complete corpus ───────────────────────────────────────
    _rebuild_bm25(collection)

    log.info("")
    log.info("=" * 60)
    log.info(f"  [DONE]  +{total_added} chunks  |  {total} total")
    log.info(f"  Database   : {config.active_vector_db_path()}")
    log.info(f"  Ingested at: {ingested_at}")
    log.info("=" * 60)
    bump_kb_revision_marker()


def _rebuild_bm25(collection) -> None:
    """Rebuild the BM25 sparse index from the full ChromaDB collection."""
    log.info("      Rebuilding BM25 keyword index from full corpus…")
    from local_rag.index.bm25_store import rebuild_bm25_from_collection
    rebuild_bm25_from_collection(collection)


if __name__ == "__main__":
    build_database()
