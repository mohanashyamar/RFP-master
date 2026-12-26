"""Delete staged uploads and/or indexed chunks for a collection without leaving orphan vectors."""

from __future__ import annotations

import glob
from pathlib import Path

from fastapi import HTTPException

from api.constants import PROJECT_NOT_FOUND_DETAIL
from api.errors import raise_from_exception
from api.ingest_dispatch import ingest_job_is_running
from api.ingest_jobs import job_store
from api.services.upload import assert_safe_filename
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError
from local_rag.org.storage import resolve_project_org_context
from local_rag.project.context import project_uploads_dir
from local_rag.project.loader import load_manifest


def _find_staged_file(uploads_dir: Path, safe_name: str) -> Path | None:
    """Locate a staged/uploaded file by basename (uploads may use nested paths from folder sync)."""
    if not uploads_dir.is_dir():
        return None
    base = uploads_dir.resolve()
    direct = uploads_dir / safe_name
    if direct.is_file() and direct.resolve().is_relative_to(base):
        return direct
    matches = [
        p
        for p in uploads_dir.rglob(glob.escape(safe_name))
        if p.is_file() and p.name == safe_name and p.resolve().is_relative_to(base)
    ]
    if not matches:
        return None
    if len(matches) > 1:
        log.warning("Staged file ambiguous match count=%d name=%s — selecting shallowest path", len(matches), safe_name)
    return min(matches, key=lambda p: len(p.parts))


def _is_index_not_found_error(exc: ValueError) -> bool:
    msg = str(exc).lower()
    return "not found" in msg


def _unlink_if_exists(path: Path | None) -> bool:
    if path is None:
        return False
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False


def delete_ingest_file(*, project_id: str, filename: str, org_id: str | None = None) -> dict:
    """Remove indexed chunks AND any matching upload/staged file for the collection.

    Because indexed files remain in uploads/ for citation preview, this always
    attempts to remove indexed chunks from the vector store and BM25 sidecar before
    unlinking the file on disk so deleting a document never leaves orphan vectors.

    Raises HTTPException for client/server errors (400/403/404/409/503/500).
    """
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    safe_name = assert_safe_filename(filename)
    job, lock = job_store.namespace(project_id)
    if ingest_job_is_running(project_id, job, lock, org_id=org_id):
        raise HTTPException(
            status_code=409,
            detail="Ingestion is running for this collection — wait for it to finish first.",
        )

    uploads = project_uploads_dir(project_id)
    staged = _find_staged_file(uploads, safe_name)

    resolved_org = org_id
    if not resolved_org:
        resolved_org, _node_id = resolve_project_org_context(project_id)

    if resolved_org:
        from local_rag.db.audit import audit_log
        from local_rag.workspace.explorer import delete_scope_document

        payload: dict | None = None
        try:
            payload = delete_scope_document(
                org_id=resolved_org,
                project_id=project_id,
                source=safe_name,
                remove_upload=False,
            )
        except OrgIsolationError as exc:
            log.warning(
                "[security] Cross-org ingest delete blocked project_id=%s file=%s org=%s error=%s",
                project_id,
                safe_name,
                resolved_org,
                exc,
            )
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            if staged is not None and _is_index_not_found_error(exc):
                payload = None
            else:
                log.warning(
                    "Ingest delete indexed failed project_id=%s file=%s org=%s error=%s",
                    project_id,
                    safe_name,
                    resolved_org,
                    exc,
                )
                raise_from_exception(exc, status_code=400)
        except RuntimeError as exc:
            if staged is not None and "CHROMA_HOST is required" in str(exc):
                payload = None
            else:
                raise

        removed_upload = _unlink_if_exists(staged)
        deleted_chunks = int((payload or {}).get("deleted_chunks") or 0)
        if deleted_chunks > 0 or removed_upload:
            from local_rag.db.ingest_document_store import soft_delete_by_source_keys

            soft_delete_by_source_keys(resolved_org, project_id, {safe_name})

        if deleted_chunks > 0 and removed_upload:
            from_where = "index_and_staging"
        elif deleted_chunks > 0:
            from_where = "index"
        elif removed_upload:
            from_where = "staging"
        else:
            raise HTTPException(status_code=400, detail=f"Document not found: {safe_name}")

        log.info(
            "Ingest delete completed project_id=%s file=%s org=%s from=%s deleted_chunks=%d removed_upload=%s",
            project_id,
            safe_name,
            resolved_org,
            from_where,
            deleted_chunks,
            removed_upload,
        )
        audit_log(
            action="ingest_delete_staged" if from_where == "staging" else "delete",
            org_id=resolved_org,
            resource_type="document",
            resource_id=safe_name,
            metadata={
                "project_id": project_id,
                "from": from_where,
                "deleted_chunks": deleted_chunks,
                "removed_upload": removed_upload,
            },
        )
        result = {
            **(payload or {}),
            "status": "deleted",
            "from": from_where,
            "project_id": project_id,
            "source": safe_name,
            "deleted_chunks": deleted_chunks,
            "removed_upload": removed_upload,
        }
        return result

    # Legacy non-org path
    from local_rag import vectorstore
    from local_rag.index import operations as index_ops
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    deleted = 0
    snapshot = RuntimeSnapshot.from_manifest(manifest)
    if vectorstore.is_ready():
        try:
            with project_runtime_scope(manifest, snapshot):
                deleted = int(
                    index_ops.delete_chunks_by_source(
                        safe_name,
                        org_id=resolved_org,
                        project_id=project_id,
                    )
                )
        except Exception as exc:
            log.error(
                "Ingest delete index chunks failed project_id=%s file=%s error=%s",
                project_id,
                safe_name,
                exc,
                exc_info=True,
            )
            from api.safe_errors import client_safe_message

            raise HTTPException(
                status_code=500,
                detail=client_safe_message(exc, context="ingest_delete", default="Index delete failed."),
            ) from exc
    elif staged is None:
        raise HTTPException(status_code=503, detail="Vector store not ready.")

    removed_upload = _unlink_if_exists(staged)
    if deleted <= 0 and not removed_upload:
        raise HTTPException(status_code=400, detail=f"Document not found: {safe_name}")

    if deleted > 0 and removed_upload:
        from_where = "index_and_staging"
    elif deleted > 0:
        from_where = "index"
    else:
        from_where = "staging"

    log.info(
        "Ingest delete completed (legacy) project_id=%s file=%s from=%s deleted_chunks=%d removed_upload=%s",
        project_id,
        safe_name,
        from_where,
        deleted,
        removed_upload,
    )
    return {
        "status": "deleted",
        "from": from_where,
        "project_id": project_id,
        "source": safe_name,
        "deleted_chunks": deleted,
        "removed_upload": removed_upload,
    }
