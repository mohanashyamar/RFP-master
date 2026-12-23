"""Delete staged uploads or indexed chunks for a collection."""

from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException

from api.errors import raise_from_exception

from api.constants import PROJECT_NOT_FOUND_DETAIL
from api.ingest_dispatch import ingest_job_is_running
from api.ingest_jobs import job_store
from api.services.upload import assert_safe_filename
from local_rag.logger import log
from local_rag.org.storage import resolve_project_org_context
from local_rag.project.context import project_uploads_dir
from local_rag.project.loader import load_manifest


def _find_staged_file(uploads_dir: Path, safe_name: str) -> Path | None:
    """Locate a staged file by basename (uploads may use nested paths from folder sync)."""
    if not uploads_dir.is_dir():
        return None
    direct = uploads_dir / safe_name
    if direct.is_file():
        return direct
    matches = [p for p in uploads_dir.rglob(safe_name) if p.is_file() and p.name == safe_name]
    if not matches:
        return None
    if len(matches) > 1:
        log.warning("Staged file ambiguous match count=%d name=%s — selecting shallowest path", len(matches), safe_name)
    return min(matches, key=lambda p: len(p.parts))


def delete_ingest_file(*, project_id: str, filename: str, org_id: str | None = None) -> dict:
    """
    Remove a staged upload before ingest, or delete indexed chunks for the collection.

    Raises HTTPException for client errors (400/404/409/503/500).
    """
    if load_manifest(project_id) is None:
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
    if staged is not None:
        staged.unlink()
        log.info("Ingest delete staged project_id=%s file=%s path=%s", project_id, safe_name, staged)
        if org_id:
            from local_rag.db.audit import audit_log

            audit_log(
                action="ingest_delete_staged",
                org_id=org_id,
                resource_type="document",
                resource_id=safe_name,
                metadata={"project_id": project_id, "from": "staging"},
            )
        return {
            "status": "deleted",
            "from": "staging",
            "project_id": project_id,
            "source": safe_name,
        }
    resolved_org = org_id
    if not resolved_org:
        resolved_org, _node_id = resolve_project_org_context(project_id)
    else:
        _node_id = None
    if resolved_org:
        from local_rag.workspace.explorer import delete_scope_document

        try:
            payload = delete_scope_document(
                org_id=resolved_org,
                project_id=project_id,
                source=safe_name,
                remove_upload=False,
            )
        except ValueError as exc:
            log.warning("Ingest delete indexed failed project_id=%s file=%s org=%s error=%s", project_id, safe_name, resolved_org, exc)
            raise_from_exception(exc, status_code=400)
        log.info("Ingest delete indexed project_id=%s file=%s org=%s", project_id, safe_name, resolved_org)
        from local_rag.db.audit import audit_log

        audit_log(
            action="delete",
            org_id=resolved_org,
            resource_type="document",
            resource_id=safe_name,
            metadata={"project_id": project_id, "from": "index"},
        )
        return {"status": "deleted", "from": "index", **payload}
    from local_rag import vectorstore
    from local_rag.index import operations as index_ops
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    snapshot = RuntimeSnapshot.from_manifest(manifest)
    if not vectorstore.is_ready():
        raise HTTPException(status_code=503, detail="Vector store not ready.")
    try:
        with project_runtime_scope(manifest, snapshot):
            deleted = index_ops.delete_chunks_by_source(
                safe_name,
                org_id=resolved_org,
                project_id=project_id,
            )
    except Exception as exc:
        log.error("Ingest delete index chunks failed project_id=%s file=%s error=%s", project_id, safe_name, exc, exc_info=True)
        from api.safe_errors import client_safe_message

        raise HTTPException(
            status_code=500,
            detail=client_safe_message(exc, context="ingest_delete", default="Index delete failed."),
        ) from exc
    if deleted <= 0:
        raise HTTPException(status_code=400, detail=f"Document not found: {safe_name}")
    log.info("Ingest delete indexed (legacy) project_id=%s file=%s deleted_chunks=%d", project_id, safe_name, deleted)
    return {
        "status": "deleted",
        "from": "index",
        "project_id": project_id,
        "source": safe_name,
        "deleted_chunks": deleted,
    }
