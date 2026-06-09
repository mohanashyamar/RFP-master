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
    return min(matches, key=lambda p: len(p.parts))


def delete_ingest_file(*, project_id: str, filename: str) -> dict:
    """
    Remove a staged upload before ingest, or delete indexed chunks for the collection.

    Raises HTTPException for client errors (400/404/409/503/500).
    """
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    safe_name = assert_safe_filename(filename)
    job, lock = job_store.namespace(project_id)
    if ingest_job_is_running(project_id, job, lock):
        raise HTTPException(
            status_code=409,
            detail="Ingestion is running for this collection — wait for it to finish first.",
        )
    uploads = project_uploads_dir(project_id)
    staged = _find_staged_file(uploads, safe_name)
    if staged is not None:
        staged.unlink()
        log.info("INGEST delete staged: project=%s file=%s path=%s", project_id, safe_name, staged)
        return {
            "status": "deleted",
            "from": "staging",
            "project_id": project_id,
            "source": safe_name,
        }
    org_id, _node_id = resolve_project_org_context(project_id)
    if org_id:
        from local_rag.workspace.explorer import delete_scope_document

        try:
            payload = delete_scope_document(
                org_id=org_id,
                project_id=project_id,
                source=safe_name,
                remove_upload=False,
            )
        except ValueError as exc:
            raise_from_exception(exc, status_code=400)
        log.info("INGEST delete indexed: project=%s file=%s", project_id, safe_name)
        from local_rag.db.audit import audit_log

        audit_log(
            action="delete",
            org_id=org_id,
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
                org_id=org_id,
                project_id=project_id,
            )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Index delete failed: {exc}") from exc
    if deleted <= 0:
        raise HTTPException(status_code=400, detail=f"Document not found: {safe_name}")
    log.info("INGEST delete indexed (legacy): project=%s file=%s", project_id, safe_name)
    return {
        "status": "deleted",
        "from": "index",
        "project_id": project_id,
        "source": safe_name,
        "deleted_chunks": deleted,
    }
