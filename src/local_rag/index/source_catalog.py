"""Lightweight indexed-source summaries without loading embedding models."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import chromadb
from chromadb.errors import NotFoundError

from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS


def aggregate_indexed_sources(metadatas: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Build per-source chunk counts and doc_hash from Chroma metadatas."""
    indexed: dict[str, dict[str, Any]] = {}
    for meta in metadatas:
        if not meta:
            continue
        src = str(meta.get("source", "") or "")
        if not src:
            continue
        hsh = str(meta.get("doc_hash", "") or "")
        if src not in indexed:
            indexed[src] = {"doc_hash": hsh, "chunk_count": 0}
        indexed[src]["chunk_count"] += 1
    return indexed


def chroma_indexed_sources(
    db_path: Path,
    collection_name: str,
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """
    Read indexed source summary via PersistentClient (no SentenceTransformer load).

    Returns (indexed_sources, doc_hashes).
    """
    client = chromadb.PersistentClient(path=str(db_path.resolve()))
    try:
        collection = client.get_collection(name=collection_name)
    except (NotFoundError, ValueError):
        return {}, set()
    if collection.count() == 0:
        return {}, set()
    data = collection.get(include=["metadatas"])
    metas = data.get("metadatas") or []
    indexed = aggregate_indexed_sources(metas)
    hashes = {info["doc_hash"] for info in indexed.values() if info.get("doc_hash")}
    return indexed, hashes


_STAGING_HASH_MAX_BYTES = 10 * 1024 * 1024


def staging_fingerprint(path: Path) -> str:
    """Staging id: content sha256 for small files, else name+size+mtime (avoids large reads)."""
    stat = path.stat()
    if stat.st_size <= _STAGING_HASH_MAX_BYTES:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    raw = f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}"
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def _load_indexed_sources_from_vectorstore() -> tuple[dict[str, dict[str, Any]], set[str]]:
    from local_rag import vectorstore

    if not vectorstore.is_ready():
        return {}, set()
    try:
        data = vectorstore.get_db()._collection.get(include=["metadatas"])
        sources = aggregate_indexed_sources(data.get("metadatas") or [])
        hashes = {info["doc_hash"] for info in sources.values() if info.get("doc_hash")}
        return sources, hashes
    except Exception:
        return {}, set()


def _indexed_catalog_entries(sources: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for name, info in sorted(sources.items()):
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        entries.append({
            "name": name,
            "ext": ext,
            "size_kb": None,
            "doc_hash": info["doc_hash"],
            "chunk_count": info["chunk_count"],
            "status": "indexed",
        })
    return entries


def _staged_catalog_entries(uploads_dir: Path, hashes: set[str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for f in sorted(uploads_dir.rglob("*")):
        if not f.is_file():
            continue
        if f.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        fp = staging_fingerprint(f)
        if fp in hashes:
            f.unlink(missing_ok=True)
            continue
        entries.append({
            "name": f.name,
            "ext": f.suffix.lower().lstrip("."),
            "size_kb": round(f.stat().st_size / 1024, 1),
            "doc_hash": fp,
            "chunk_count": None,
            "status": "pending",
        })
    return entries


def list_upload_catalog(
    uploads_dir: Path,
    *,
    indexed_sources: dict[str, dict[str, Any]] | None = None,
    indexed_hashes: set[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """
    Merge indexed sources with staged uploads.

    When ``indexed_sources`` is omitted and vectorstore is ready, uses the in-process
    collection. Pass precomputed summaries from ``chroma_indexed_sources`` to avoid
    loading embedding models (bench file list / delete refresh).
    """
    uploads_dir.mkdir(parents=True, exist_ok=True)
    if indexed_sources is None:
        sources, hashes = _load_indexed_sources_from_vectorstore()
    else:
        sources = indexed_sources
        hashes = indexed_hashes or set()
    files = _indexed_catalog_entries(sources)
    files.extend(_staged_catalog_entries(uploads_dir, hashes))
    return {"files": files}


def refresh_vectorstore_sidecars() -> None:
    """Reload BM25 + source list cache without reloading embedding models."""
    from local_rag import vectorstore
    from local_rag.vectorstore import bump_kb_revision_marker

    if not vectorstore.is_ready():
        return
    vectorstore.get_db().refresh_sidecars()
    bump_kb_revision_marker()
