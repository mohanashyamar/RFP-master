"""Replace prior index entries when the same file bytes appear under a new source key."""

from __future__ import annotations

from typing import Callable

from local_rag.db.ingest_document_store import list_active_by_doc_hash, soft_delete_by_source_keys
from local_rag.ingest.doc_hash_catalog import indexed_sources_for_doc_hash
from local_rag.ingest.file_state import FileHashTracker
from local_rag.ingest.source_removal import remove_chunks_for_source
from local_rag.logger import log


def _prior_sources_for_doc_hash(
    collection,
    doc_hash: str,
    *,
    org_id: str | None,
    project_id: str | None,
    exclude_source: str,
) -> list[str]:
    registry_sources = [
        row.source_key
        for row in list_active_by_doc_hash(
            org_id or "",
            project_id or "",
            doc_hash,
            exclude_source=exclude_source,
        )
        if org_id and project_id
    ]
    index_sources = indexed_sources_for_doc_hash(
        collection,
        doc_hash,
        org_id=org_id,
        project_id=project_id,
        exclude_source=exclude_source,
    )
    merged: list[str] = []
    seen: set[str] = set()
    for src in registry_sources + index_sources:
        if src and src not in seen:
            seen.add(src)
            merged.append(src)
    return merged


def reconcile_doc_hash_rename(
    collection,
    source_key: str,
    doc_hash: str,
    hash_tracker: FileHashTracker,
    stats,
    *,
    embedding_fn=None,
    dry_run: bool = False,
    on_note: Callable[[str], None] | None = None,
) -> None:
    """Delete chunks registered under other source keys that share ``doc_hash``."""
    prior_sources = _prior_sources_for_doc_hash(
        collection,
        doc_hash,
        org_id=hash_tracker.org_id,
        project_id=hash_tracker.project_id,
        exclude_source=source_key,
    )
    if not prior_sources:
        return
    removed_sources: list[str] = []
    for old_source in prior_sources:
        if dry_run:
            removed_sources.append(old_source)
            continue
        deleted, removed_ids = remove_chunks_for_source(
            collection,
            old_source,
            org_id=hash_tracker.org_id,
            project_id=hash_tracker.project_id,
            embedding_fn=embedding_fn,
        )
        stats.deleted += deleted
        stats.deleted_chunk_ids.extend(removed_ids)
        hash_tracker.remove_keys({old_source})
        removed_sources.append(old_source)
    if not dry_run and hash_tracker.org_id and hash_tracker.project_id:
        soft_delete_by_source_keys(
            hash_tracker.org_id,
            hash_tracker.project_id,
            set(prior_sources),
        )
    others = ", ".join(removed_sources)
    message = (
        f"{source_key}: replaced prior index for {others} (same file content)"
    )
    log.info("      %s", message)
    if on_note is not None:
        on_note(message)
