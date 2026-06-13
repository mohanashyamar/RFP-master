"""Folder connector staging + ingest kickoff."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Callable

from fastapi import HTTPException

from api.ingest_dispatch import ingest_job_is_running
from api.services.ingest_readiness import require_embedding_ready_for_ingest
from local_rag.ingest.connectors.local_folder import stage_folder_to_staging
from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
from local_rag.logger import log
from local_rag.project import apply_project, load_manifest
from local_rag.project.context import resolve_uploads_dir


def connector_allowed_roots() -> list[Path]:
    raw = os.getenv("CONNECTOR_ALLOWED_ROOTS", "").strip()
    if not raw:
        return []
    return [Path(p.strip()).resolve() for p in raw.split(os.pathsep) if p.strip()]


def path_under_connector_root(path: Path) -> bool:
    resolved = path.resolve()
    for root in connector_allowed_roots():
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def run_folder_connector(
    project_id: str,
    *,
    source_path: str,
    clean_first: bool,
    sweep_removed_sources: bool = False,
    run_ingest: Callable[[bool, list[str] | None, list[str], bool], None],
    job_lock,
    job_state: dict,
    project_not_found_detail: str,
) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=project_not_found_detail)
    roots = connector_allowed_roots()
    if not roots:
        raise HTTPException(
            status_code=503,
            detail="Folder sync is not enabled. Set CONNECTOR_ALLOWED_ROOTS on the server.",
        )
    source = Path(source_path).expanduser()
    if not source.is_dir():
        raise HTTPException(status_code=400, detail="Source path is not a directory.")
    if not path_under_connector_root(source):
        log.warning("[security] Folder connector path outside allowed roots project_id=%s path=%s", project_id, source)
        raise HTTPException(status_code=403, detail="Source path is outside allowed connector roots.")
    apply_project(manifest, sync_process_runtime=True)
    exts_raw = (manifest.corpus or {}).get("allowed_extensions") or []
    extensions = (
        frozenset(f".{str(e).lower().lstrip('.')}" for e in exts_raw)
        if exts_raw
        else None
    )
    staging = resolve_uploads_dir()
    staged = stage_folder_to_staging(source, staging, extensions=extensions)
    staged_paths = [str(p) for p in staged]
    if not staged_paths and not clean_first:
        raise HTTPException(status_code=400, detail="No supported files found in source folder.")
    require_embedding_ready_for_ingest(project_id)
    if ingest_job_is_running(project_id, job_state, job_lock):
        raise HTTPException(status_code=409, detail="Ingestion already running.")
    fmts = [e.lstrip(".") for e in (extensions or SUPPORTED_EXTENSIONS)]
    thread = threading.Thread(
        target=run_ingest,
        args=(clean_first, fmts, staged_paths, sweep_removed_sources),
        daemon=True,
    )
    thread.start()
    log.info("Folder connector staged project_id=%s files=%d source=%s", project_id, len(staged_paths), source)
    return {
        "ok": True,
        "staged_count": len(staged_paths),
        "status": "ingest_started",
        "sweep_removed_sources": sweep_removed_sources,
    }
