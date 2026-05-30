"""Empty-search diagnostics for a project."""

from __future__ import annotations

from fastapi import HTTPException

from local_rag.project import apply_project, load_manifest
from local_rag.project.troubleshoot import diagnose_empty_search


def troubleshoot_search(project_id: str, query: str) -> dict:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    apply_project(manifest, sync_process_runtime=True)
    return diagnose_empty_search(project_id, query)
