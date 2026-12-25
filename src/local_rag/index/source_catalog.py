"""Lightweight indexed-source summaries without loading embedding models."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
from local_rag.logger import log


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
    _db_path: Path,
    collection_name: str | list[str],
    *,
    tenant: str | None = None,
    database: str | None = None,
    org_id: str | None = None,
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """
    Read indexed source summary without loading embedding models.

    HTTP mode: pass ``tenant`` and ``database`` from the project index block.
    ``db_path`` is retained for backward-compatible call signatures and ignored.

    Returns (indexed_sources, doc_hashes).
    """
    try:
        from chromadb.errors import NotFoundError
    except ImportError:
        NotFoundError = KeyError  # type: ignore[misc,assignment]
    from local_rag.vectorstore.chroma_client import open_chroma_for_index

    try:
        client = open_chroma_for_index(
            tenant=tenant,
            database=database,
        )
    except ValueError as exc:
        log.warning("Indexed source lookup skipped: %s", exc)
        return {}, set()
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
    oid = (org_id or "").strip()
    if oid:
        data = collection.get(where={"org_id": {"$eq": oid}}, include=["metadatas"])
    else:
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


def project_indexed_sources(
    project_id: str,
    *,
    org_id: str | None = None,
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """
    Indexed sources for a collection's vector store (manifest index block).

    Does not use the in-process active vectorstore — safe when listing uploads for
    a library that is not the globally applied project.
    """
    from local_rag.org.isolation import OrgIsolationError
    from local_rag.org.storage import resolve_vector_index_for_project
    from local_rag.project.loader import load_manifest
    from local_rag.runtime_config.paths import active_project_root

    manifest = load_manifest(project_id)
    if manifest is None:
        return {}, set()
    index_block = dict(manifest.index or {})
    try:
        index_block = resolve_vector_index_for_project(project_id, index_block)
    except OrgIsolationError as exc:
        log.warning(
            "Skipping indexed source lookup for unlinked collection %s: %s",
            project_id,
            exc,
        )
        return {}, set()
    collection = str(index_block.get("collection", "kb")).strip() or "kb"
    backend = str(index_block.get("backend", "chroma")).strip().lower() or "chroma"
    if backend in {"pgvector", "qdrant"}:
        from local_rag.index.dense.source_listing import dense_indexed_sources
        from local_rag.org.storage import require_project_org_id

        resolved_org = (org_id or "").strip() or require_project_org_id(project_id)
        return dense_indexed_sources(
            backend,
            collection=collection,
            org_id=resolved_org,
        )
    path_rel = str(index_block.get("path", "")).strip()
    db_path = active_project_root() / path_rel if path_rel else Path(".")
    tenant = str(index_block.get("tenant", "")).strip() or None
    database = str(index_block.get("database", "")).strip() or None
    return chroma_indexed_sources(
        db_path,
        collection,
        tenant=tenant,
        database=database,
        org_id=(org_id or "").strip() or None,
    )


def _load_indexed_sources_from_vectorstore() -> tuple[dict[str, dict[str, Any]], set[str]]:
    from local_rag import vectorstore
    from local_rag.runtime_config.snapshot import get_scoped_request_snapshot

    if not vectorstore.is_ready():
        return {}, set()
    if get_scoped_request_snapshot() is None:
        log.warning(
            "Skipping active vectorstore source catalog lookup without scoped runtime snapshot.",
        )
        return {}, set()
    try:
        from local_rag.index.runtime_status import active_backend_name

        if active_backend_name() != "chroma":
            status = vectorstore.status()
            sources = {
                name: {"doc_hash": "", "chunk_count": 0}
                for name in (status.source_files or [])
            }
            return sources, set()
        data = vectorstore.get_db()._collection.get(include=["metadatas"])
        sources = aggregate_indexed_sources(data.get("metadatas") or [])
        hashes = {info["doc_hash"] for info in sources.values() if info.get("doc_hash")}
        return sources, hashes
    except Exception as exc:
        log.warning("Vectorstore source catalog fallback failed: %s", exc)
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


def _indexed_source_basenames(indexed_sources: dict[str, dict[str, Any]]) -> set[str]:
    names: set[str] = set()
    for key in indexed_sources:
        names.add(key)
        base = Path(key).name
        if base:
            names.add(base)
    return names


def _staged_file_already_indexed(
    path: Path,
    *,
    indexed_sources: dict[str, dict[str, Any]],
    indexed_hashes: set[str],
) -> bool:
    """True when this staged upload is already represented in the vector index."""
    if path.name in _indexed_source_basenames(indexed_sources):
        return True
    if not indexed_hashes:
        return False
    try:
        from local_rag.ingest.chunking import file_hash

        return file_hash(path) in indexed_hashes
    except OSError:
        return False


def _remove_staged_upload(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("Could not remove staged upload %s: %s", path, exc)


def _staged_catalog_entries(
    uploads_dir: Path,
    indexed_hashes: set[str],
    indexed_sources: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for f in sorted(uploads_dir.rglob("*")):
        if not f.is_file():
            continue
        if f.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        if _staged_file_already_indexed(
            f,
            indexed_sources=indexed_sources,
            indexed_hashes=indexed_hashes,
        ):
            _remove_staged_upload(f)
            continue
        fp = staging_fingerprint(f)
        if fp in indexed_hashes:
            _remove_staged_upload(f)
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


def _dedupe_catalog_entries(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per filename; indexed wins over pending when both exist."""
    by_name: dict[str, dict[str, Any]] = {}
    for entry in files:
        name = entry["name"]
        prior = by_name.get(name)
        if prior is None or entry.get("status") == "indexed":
            by_name[name] = entry
    return sorted(by_name.values(), key=lambda row: row["name"].lower())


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
    files.extend(_staged_catalog_entries(uploads_dir, hashes, sources))
    return {"files": _dedupe_catalog_entries(files)}


def refresh_vectorstore_sidecars() -> None:
    """Reload BM25 + source list cache without reloading embedding models."""
    from local_rag import vectorstore
    from local_rag.vectorstore import bump_kb_revision_marker

    if not vectorstore.is_ready():
        return
    vectorstore.get_db().refresh_sidecars()
    bump_kb_revision_marker()
