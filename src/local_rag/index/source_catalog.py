"""Lightweight indexed-source summaries without loading embedding models."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

import chromadb
from chromadb.errors import NotFoundError

from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

_log = logging.getLogger(__name__)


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
    collection_name: str | list[str],
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """
    Read indexed source summary via PersistentClient (no SentenceTransformer load).

    Returns (indexed_sources, doc_hashes).
    """
    from local_rag.vectorstore.chroma_client import create_chroma_client

    client = create_chroma_client(path=str(db_path.resolve()))
    collection_names = [collection_name] if isinstance(collection_name, str) else list(collection_name)
    collection = None
    for name in collection_names:
        try:
            collection = client.get_collection(name=name)
            break
        except (NotFoundError, ValueError):
            continue
    if collection is None:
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


def project_indexed_sources(project_id: str) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """
    Indexed sources for a collection's vector store (manifest index block).

    Does not use the in-process active vectorstore — safe when listing uploads for
    a library that is not the globally applied project.
    """
    from local_rag.org.isolation import OrgIsolationError
    from local_rag.org.storage import (
        org_collection_legacy_candidates,
        resolve_project_org_context,
        resolve_vector_index_for_project,
    )
    from local_rag.project.loader import load_manifest
    from local_rag.runtime_config.paths import active_project_root

    manifest = load_manifest(project_id)
    if manifest is None:
        return {}, set()
    index_block = dict(manifest.index or {})
    try:
        index_block = resolve_vector_index_for_project(project_id, index_block)
    except OrgIsolationError as exc:
        _log.warning(
            "Skipping indexed source lookup for unlinked collection %s: %s",
            project_id,
            exc,
        )
        return {}, set()
    path_rel = str(index_block.get("path", "")).strip()
    collection = str(index_block.get("collection", "kb")).strip() or "kb"
    if not path_rel:
        return {}, set()
    db_path = active_project_root() / path_rel
    org_id, _node_id = resolve_project_org_context(project_id)
    collection_names = [collection]
    if org_id:
        for legacy_name in org_collection_legacy_candidates(org_id):
            if legacy_name not in collection_names:
                collection_names.append(legacy_name)
    return chroma_indexed_sources(db_path, collection_names)


def _load_indexed_sources_from_vectorstore() -> tuple[dict[str, dict[str, Any]], set[str]]:
    from local_rag import vectorstore
    from local_rag.runtime_config.snapshot import get_scoped_request_snapshot

    if not vectorstore.is_ready():
        return {}, set()
    if get_scoped_request_snapshot() is None:
        _log.warning(
            "Skipping active vectorstore source catalog lookup without scoped runtime snapshot.",
        )
        return {}, set()
    try:
        data = vectorstore.get_db()._collection.get(include=["metadatas"])
        sources = aggregate_indexed_sources(data.get("metadatas") or [])
        hashes = {info["doc_hash"] for info in sources.values() if info.get("doc_hash")}
        return sources, hashes
    except Exception as exc:
        _log.warning("Vectorstore source catalog fallback failed: %s", exc)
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
    loading embedding models (ingest file list / delete refresh).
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
