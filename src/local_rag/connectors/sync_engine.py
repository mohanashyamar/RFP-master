"""Incremental connector sync engine wired to project uploads, BM25 index, and document_acl."""

from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from local_rag.connectors import create_connector
from local_rag.connectors.base import (
    BaseConnector,
    ConnectorDocument,
    ConnectorError,
    SyncCursor,
    SyncStats,
)
from local_rag.connectors.credentials import redact_secrets_from_text
from local_rag.connectors.store import (
    get_connector_runtime_config,
    update_connector_sync_state,
)
from local_rag.connectors.store_items import (
    delete_synced_item,
    list_synced_items_map,
    record_sync_run,
    upsert_synced_item,
)
from local_rag.db_crypto import prepare_storage_batch
from local_rag.index.bm25_incremental import (
    _bm25_sidecar_write_lock,
    _clear_empty_bm25_sidecar,
    _load_bm25_corpus_rows,
)
from local_rag.index.bm25_store import _write_json_corpus
from local_rag.index.types import tokenize_for_bm25
from local_rag.ingest.chunk_meta import chunk_item_to_index_meta
from local_rag.ingest.chunking import file_hash, process_file_chunks
from local_rag.org.context import set_active_org_id, reset_active_org_id
from local_rag.project.context import (
    project_uploads_dir,
    reset_scoped_project_id,
    set_scoped_project_id,
)
from local_rag.project.loader import project_dir
from local_rag.security.document_acl import (
    ACCESS_MODE_KEY,
    ACCESS_READ_KEY,
    acl_fields_from_source,
)

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_doc_filename(connector_id: str, external_id: str, title: str) -> str:
    ext_hash = hashlib.sha256(external_id.encode("utf-8")).hexdigest()[:12]
    stem = _SAFE_NAME_RE.sub("_", (title or "doc").strip()).strip("._")[:48] or "doc"
    return f"{connector_id}__{stem}__{ext_hash}.md"


def _connector_upload_path(project_id: str, connector_id: str, doc_name: str) -> Path:
    base = (project_uploads_dir(project_id) / "connectors" / connector_id).resolve()
    base.mkdir(parents=True, exist_ok=True)
    target = (base / doc_name).resolve()
    if target == base or not target.is_relative_to(base):
        raise ValueError("Invalid connector document path.")
    return target


def _project_bm25_dir(project_id: str, *, org_id: str | None = None) -> Path:
    from local_rag.project.loader import load_manifest

    manifest = load_manifest(project_id)
    if manifest is not None:
        from local_rag.org.context import reset_active_org_id, set_active_org_id
        from local_rag.project_scope import project_runtime_scope
        from local_rag.runtime_config.paths import active_project_root
        from local_rag.runtime_config.snapshot import RuntimeSnapshot

        snapshot = RuntimeSnapshot.from_manifest(manifest)
        org_token = set_active_org_id(org_id) if org_id else None
        try:
            with project_runtime_scope(manifest, snapshot):
                bm25_path = Path(snapshot.active_bm25_path(active_project_root()))
                db_path = bm25_path.parent if bm25_path.suffix else bm25_path
                db_path.mkdir(parents=True, exist_ok=True)
                return db_path
        finally:
            if org_token is not None:
                reset_active_org_id(org_token)
    db_path = project_dir(project_id) / "vector_db"
    db_path.mkdir(parents=True, exist_ok=True)
    return db_path


def _acl_dict_for_doc(doc: ConnectorDocument) -> dict[str, Any]:
    return {
        "visibility": doc.visibility,
        "acl_emails": list(doc.acl_emails),
        "acl_roles": list(doc.acl_roles),
    }


def _apply_bm25_upsert_and_deletes(
    *,
    project_id: str,
    removed_doc_names: set[str],
    added_rows: list[tuple[str, str, dict[str, Any]]],
    org_id: str | None = None,
) -> None:
    """Atomically replace/remove connector chunks in the project's signed BM25 sidecar."""
    if not removed_doc_names and not added_rows:
        return
    db_path = _project_bm25_dir(project_id, org_id=org_id)
    with _bm25_sidecar_write_lock(db_path):
        existing = _load_bm25_corpus_rows(db_path)
        if existing is None:
            ids, documents, metadatas = [], [], []
        else:
            ids, documents, metadatas = existing

        kept_ids: list[str] = []
        kept_docs: list[str] = []
        kept_metas: list[dict[str, Any]] = []
        for cid, text, meta in zip(ids, documents, metadatas):
            src = str((meta or {}).get("source") or "")
            if src in removed_doc_names:
                continue
            kept_ids.append(cid)
            kept_docs.append(text)
            kept_metas.append(meta)

        for cid, text, meta in added_rows:
            kept_ids.append(cid)
            kept_docs.append(text)
            kept_metas.append(meta)

        if not kept_ids:
            _clear_empty_bm25_sidecar(db_path)
            return

        tokenized = [tokenize_for_bm25(doc) for doc in kept_docs]
        stored_docs, stored_metas = prepare_storage_batch(kept_docs, kept_metas)
        _write_json_corpus(
            db_path,
            ids=kept_ids,
            documents=stored_docs,
            metadatas=stored_metas,
            tokenized=tokenized,
        )


def _chunk_and_build_rows(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
    doc: ConnectorDocument,
    doc_name: str,
    file_path: Path,
    now_iso: str,
) -> list[tuple[str, str, dict[str, Any]]]:
    acl_fields = acl_fields_from_source(
        visibility=doc.visibility,
        acl_emails=doc.acl_emails,
        acl_roles=doc.acl_roles,
    )
    chunks = process_file_chunks(str(file_path))
    doc_digest = file_hash(file_path)
    rows: list[tuple[str, str, dict[str, Any]]] = []

    if not chunks and doc.content.strip():
        from local_rag.ingest.chunking_helpers import _safety_process_chunk_text

        safe_text = _safety_process_chunk_text(
            doc.content.strip(),
            source_label=doc_name,
        )
        if safe_text is not None and safe_text.strip():
            safe_clean = safe_text.strip()
            chunks = [{
                "embed_text": safe_clean,
                "document": safe_clean,
                "page": 1,
                "total": 1,
                "content_hash": hashlib.sha256(safe_clean.encode("utf-8")).hexdigest()[:16],
            }]

    for idx, ch in enumerate(chunks):
        text_val = str(ch.get("embed_text") or ch.get("document") or ch.get("text") or "").strip()
        if not text_val:
            continue
        meta = chunk_item_to_index_meta(
            ch,
            source=doc_name,
            file_type="md",
            doc_hash=doc_digest,
            ingested_at=now_iso,
            chunk_index=idx,
            scope_fields={"org_id": org_id, "project_id": project_id},
        )
        meta["org_id"] = org_id
        meta["project_id"] = project_id
        meta["connector_id"] = connector_id
        meta["external_id"] = doc.external_id
        meta["source_url"] = doc.source_url
        meta["title"] = doc.title
        meta[ACCESS_MODE_KEY] = acl_fields[ACCESS_MODE_KEY]
        if ACCESS_READ_KEY in acl_fields:
            meta[ACCESS_READ_KEY] = acl_fields[ACCESS_READ_KEY]
        else:
            meta.pop(ACCESS_READ_KEY, None)

        chunk_id = f"{doc_name}::chunk::{idx}"
        rows.append((chunk_id, text_val, meta))
    return rows


def cleanup_connector_documents(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
) -> int:
    """Remove all uploaded files and BM25 + dense index entries belonging to a connector."""
    from local_rag.connectors.sync_lock import connector_sync_lock

    with connector_sync_lock(org_id=org_id, project_id=project_id, connector_id=connector_id):
        return _cleanup_connector_documents_locked(
            org_id=org_id,
            project_id=project_id,
            connector_id=connector_id,
        )


def _cleanup_connector_documents_locked(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
) -> int:
    """Remove all uploaded files and BM25 index entries belonging to a connector."""
    existing_items = list_synced_items_map(
        org_id=org_id,
        project_id=project_id,
        connector_id=connector_id,
    )
    removed_names: set[str] = set()
    for item in existing_items.values():
        doc_name = str(item.get("doc_name") or "")
        if doc_name:
            removed_names.add(doc_name)
            try:
                path = _connector_upload_path(project_id, connector_id, doc_name)
                if path.is_file():
                    path.unlink()
            except OSError:
                pass
    if removed_names:
        from local_rag.connectors.sync_dense import apply_dense_upsert_and_deletes

        apply_dense_upsert_and_deletes(
            org_id=org_id,
            project_id=project_id,
            removed_doc_names=removed_names,
            added_rows=[],
        )
        _apply_bm25_upsert_and_deletes(
            project_id=project_id,
            removed_doc_names=removed_names,
            added_rows=[],
            org_id=org_id,
        )
    return len(removed_names)


def run_connector_sync(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
    full_sync: bool = False,
    triggered_by: str = "",
    http_client: httpx.Client | None = None,
    connector_override: BaseConnector | None = None,
) -> dict[str, Any]:
    """Execute an incremental or full sync for one connector and update project index + ACLs."""
    from local_rag.connectors.sync_lock import connector_sync_lock

    with connector_sync_lock(org_id=org_id, project_id=project_id, connector_id=connector_id):
        return _run_connector_sync_locked(
            org_id=org_id,
            project_id=project_id,
            connector_id=connector_id,
            full_sync=full_sync,
            triggered_by=triggered_by,
            http_client=http_client,
            connector_override=connector_override,
        )


def _run_connector_sync_locked(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
    full_sync: bool = False,
    triggered_by: str = "",
    http_client: httpx.Client | None = None,
    connector_override: BaseConnector | None = None,
) -> dict[str, Any]:
    runtime_cfg = get_connector_runtime_config(
        org_id=org_id,
        project_id=project_id,
        connector_id=connector_id,
    )
    if runtime_cfg is None:
        raise ValueError(f"Connector {connector_id!r} not found.")

    secret_values = list(runtime_cfg.credentials.values())
    started_at = _now_iso()
    t0 = time.monotonic()
    stats = SyncStats()
    next_cursor: SyncCursor = runtime_cfg.cursor
    status = "completed"

    try:
        connector = connector_override or create_connector(runtime_cfg, http_client=http_client)
        try:
            docs, next_cursor = connector.fetch_changes(
                cursor=None if full_sync else runtime_cfg.cursor,
                full_sync=full_sync,
            )
        finally:
            if connector_override is None:
                connector.close()
    except Exception as exc:
        status = "failed"
        safe_err = redact_secrets_from_text(str(exc), secret_values)
        stats.errors.append(safe_err)
        stats.duration_ms = int((time.monotonic() - t0) * 1000)
        finished_at = _now_iso()
        update_connector_sync_state(
            org_id=org_id,
            project_id=project_id,
            connector_id=connector_id,
            cursor=runtime_cfg.cursor,
            status=status,
            synced_at=finished_at,
        )
        return record_sync_run(
            org_id=org_id,
            project_id=project_id,
            connector_id=connector_id,
            status=status,
            full_sync=full_sync,
            items_seen=0,
            items_added=0,
            items_updated=0,
            items_skipped=0,
            items_deleted=0,
            errors=stats.errors,
            duration_ms=stats.duration_ms,
            triggered_by=triggered_by,
            started_at=started_at,
            finished_at=finished_at,
        )

    existing_map = list_synced_items_map(
        org_id=org_id,
        project_id=project_id,
        connector_id=connector_id,
    )
    removed_doc_names: set[str] = set()
    added_bm25_rows: list[tuple[str, str, dict[str, Any]]] = []
    pending_upserts: list[dict[str, Any]] = []
    pending_deletes: list[str] = []
    now_iso = _now_iso()

    seen_external_ids: set[str] = set()
    org_token = set_active_org_id(org_id)
    project_token = set_scoped_project_id(project_id)
    try:
        for doc in docs:
            stats.items_seen += 1
            if not doc.external_id:
                stats.items_skipped += 1
                continue
            seen_external_ids.add(doc.external_id)
            prev = existing_map.get(doc.external_id)

            if doc.deleted:
                if prev is None:
                    stats.items_skipped += 1
                    continue
                old_doc_name = str(prev.get("doc_name") or "")
                if old_doc_name:
                    removed_doc_names.add(old_doc_name)
                    try:
                        p = _connector_upload_path(project_id, connector_id, old_doc_name)
                        if p.is_file():
                            p.unlink()
                    except OSError:
                        pass
                pending_deletes.append(doc.external_id)
                stats.items_deleted += 1
                continue

            new_acl = _acl_dict_for_doc(doc)
            if (
                prev is not None
                and not full_sync
                and str(prev.get("content_hash") or "") == doc.content_hash
                and (prev.get("acl") or {}) == new_acl
            ):
                stats.items_skipped += 1
                continue

            try:
                doc_name = (
                    str(prev["doc_name"])
                    if prev is not None and prev.get("doc_name")
                    else _safe_doc_filename(connector_id, doc.external_id, doc.title)
                )
                file_path = _connector_upload_path(project_id, connector_id, doc_name)
                header = f"# {doc.title}\n\n"
                if doc.source_url:
                    header += f"Source: {doc.source_url}\n\n"
                body = doc.content if doc.content.lstrip().startswith("# ") else f"{header}{doc.content}"
                file_path.write_text(body, encoding="utf-8")

                rows = _chunk_and_build_rows(
                    org_id=org_id,
                    project_id=project_id,
                    connector_id=connector_id,
                    doc=doc,
                    doc_name=doc_name,
                    file_path=file_path,
                    now_iso=now_iso,
                )
                removed_doc_names.add(doc_name)
                added_bm25_rows.extend(rows)

                pending_upserts.append({
                    "external_id": doc.external_id,
                    "content_hash": doc.content_hash,
                    "doc_name": doc_name,
                    "title": doc.title,
                    "source_url": doc.source_url,
                    "visibility": doc.visibility,
                    "acl": new_acl,
                })
                if prev is None:
                    stats.items_added += 1
                else:
                    stats.items_updated += 1
            except Exception as exc:
                safe_err = redact_secrets_from_text(
                    f"Item {doc.external_id}: {exc}",
                    secret_values,
                )
                stats.errors.append(safe_err)

        if full_sync:
            for ext_id, prev in existing_map.items():
                if ext_id in seen_external_ids:
                    continue
                old_doc_name = str(prev.get("doc_name") or "")
                if old_doc_name:
                    removed_doc_names.add(old_doc_name)
                    try:
                        p = _connector_upload_path(project_id, connector_id, old_doc_name)
                        if p.is_file():
                            p.unlink()
                    except OSError:
                        pass
                pending_deletes.append(ext_id)
                stats.items_deleted += 1

        from local_rag.connectors.sync_dense import (
            apply_dense_upsert_and_deletes,
            rollback_dense_rows,
        )

        # Dual-write atomicity: write dense first, then BM25; on BM25 failure, roll back dense rows.
        dual_write_ok = True
        try:
            apply_dense_upsert_and_deletes(
                org_id=org_id,
                project_id=project_id,
                removed_doc_names=removed_doc_names,
                added_rows=added_bm25_rows,
            )
        except Exception as dense_exc:
            dual_write_ok = False
            stats.errors.append(
                redact_secrets_from_text(f"Dense index update failed: {dense_exc}", secret_values)
            )
        if dual_write_ok:
            try:
                _apply_bm25_upsert_and_deletes(
                    project_id=project_id,
                    removed_doc_names=removed_doc_names,
                    added_rows=added_bm25_rows,
                    org_id=org_id,
                )
            except Exception as bm25_exc:
                dual_write_ok = False
                rollback_dense_rows(
                    org_id=org_id,
                    project_id=project_id,
                    added_rows=added_bm25_rows,
                )
                stats.errors.append(
                    redact_secrets_from_text(f"BM25 index update failed: {bm25_exc}", secret_values)
                )
        if dual_write_ok:
            for ext_id in pending_deletes:
                delete_synced_item(
                    org_id=org_id,
                    project_id=project_id,
                    connector_id=connector_id,
                    external_id=ext_id,
                )
            for item in pending_upserts:
                upsert_synced_item(
                    org_id=org_id,
                    project_id=project_id,
                    connector_id=connector_id,
                    **item,
                )
        else:
            stats.items_added = 0
            stats.items_updated = 0
            stats.items_deleted = 0
    finally:
        reset_scoped_project_id(project_token)
        reset_active_org_id(org_token)

    if stats.errors:
        status = "partial" if (stats.items_added + stats.items_updated + stats.items_deleted) > 0 else "failed"

    stats.duration_ms = int((time.monotonic() - t0) * 1000)
    finished_at = _now_iso()
    persisted_cursor = runtime_cfg.cursor if stats.errors else next_cursor
    update_connector_sync_state(
        org_id=org_id,
        project_id=project_id,
        connector_id=connector_id,
        cursor=persisted_cursor,
        status=status,
        synced_at=finished_at,
    )
    return record_sync_run(
        org_id=org_id,
        project_id=project_id,
        connector_id=connector_id,
        status=status,
        full_sync=full_sync,
        items_seen=stats.items_seen,
        items_added=stats.items_added,
        items_updated=stats.items_updated,
        items_skipped=stats.items_skipped,
        items_deleted=stats.items_deleted,
        errors=stats.errors,
        duration_ms=stats.duration_ms,
        triggered_by=triggered_by,
        started_at=started_at,
        finished_at=finished_at,
    )
