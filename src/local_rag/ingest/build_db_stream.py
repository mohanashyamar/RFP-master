"""Streaming file ingest path (bounded memory per document)."""

from __future__ import annotations

from pathlib import Path

from local_rag.ingest.build_db_run import IngestRunStats, _file_has_indexed_chunks
from local_rag.ingest.cancel import IngestCancelToken
from local_rag.ingest.chunking import file_hash
from local_rag.ingest.file_state import FileHashTracker
from local_rag.ingest.source_key import ingest_source_key
from local_rag.logger import log


def ingest_file_streaming(
    stats: IngestRunStats,
    collection,
    embedding_fn,
    filepath: Path,
    *,
    ingested_at: str,
    staging_roots: list[Path] | None,
    hash_tracker: FileHashTracker,
    cancel_token: IngestCancelToken | None,
    dry_run: bool,
    scope_fields: dict | None = None,
    ingest_source: str = "api:ingest",
) -> None:
    from local_rag.ingest.chunking_stream import iter_file_chunks_with_quarantine
    from local_rag.ingest.chroma_persist import ingest_streaming_file

    cancel_check = cancel_token.as_check() if cancel_token is not None else None
    tallies: dict[str, int] = {}
    from local_rag.ingest.build_db_parse import iter_chunks_with_timeout

    raw_iter = iter_file_chunks_with_quarantine(
        str(filepath),
        ingest_source=ingest_source,
        tallies=tallies,
    )
    chunk_iter = iter_chunks_with_timeout(
        raw_iter,
        filepath_str=str(filepath),
        cancel_token=cancel_token,
    )
    added, deleted, unchanged, new_ids, removed_ids, file_errors = ingest_streaming_file(
        collection,
        embedding_fn,
        filepath,
        chunk_iter,
        ingested_at=ingested_at,
        staging_roots=staging_roots,
        cancel_check=cancel_check,
        dry_run=dry_run,
        scope_fields=scope_fields,
        project_id=hash_tracker.project_id,
    )
    stats.quarantined += int(tallies.get("quarantined", 0))
    stats.dropped += int(tallies.get("dropped", 0))
    stats.added += added
    stats.deleted += deleted
    stats.unchanged += unchanged
    stats.added_chunk_ids.extend(new_ids)
    stats.deleted_chunk_ids.extend(removed_ids)
    stats.errors.extend(file_errors)
    if added > 0 or deleted > 0:
        from local_rag.telemetry.metrics import record_ingest_chunk_delta

        record_ingest_chunk_delta(added=added, deleted=deleted)
    if file_errors:
        return
    if dry_run:
        return
    source_key = ingest_source_key(
        filepath,
        staging_roots=staging_roots,
        project_id=hash_tracker.project_id,
    )
    digest = file_hash(filepath)
    if (
        added == 0
        and unchanged == 0
        and not _file_has_indexed_chunks(
            collection,
            source_key,
            org_id=hash_tracker.org_id,
            project_id=hash_tracker.project_id,
        )
    ):
        log.warning(
            "%s: parsed to zero indexed chunks — not recording ingest_state hash",
            source_key,
        )
        return
    hash_tracker.record(source_key, digest)
    if hash_tracker.org_id and hash_tracker.project_id:
        from local_rag.db.ingest_document_store import register_ingested_document

        register_ingested_document(
            hash_tracker.org_id,
            hash_tracker.project_id,
            source_key,
            digest,
        )
