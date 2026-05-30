"""Org-level empty-search diagnostics."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from local_rag.project import apply_project, load_manifest
from local_rag.project.troubleshoot import diagnose_empty_search
from local_rag.workspace.org import project_ids_for_org


def troubleshoot_org_search(org_id: str, query: str, project_id: str | None = None) -> dict[str, Any]:
    """Run empty-search diagnostics for one project or the first project in the org."""
    pids = project_ids_for_org(org_id)
    if not pids:
        raise HTTPException(status_code=404, detail=f"No projects linked to organization: {org_id}")
    target = project_id or pids[0]
    if project_id and project_id not in pids:
        raise HTTPException(status_code=404, detail=f"Project {project_id} is not in organization {org_id}")
    manifest = load_manifest(target)
    if manifest is None:
        raise HTTPException(status_code=404, detail=f"Project not found: {target}")
    apply_project(manifest, sync_process_runtime=True)
    result = diagnose_empty_search(target, query)
    return {"org_id": org_id, "project_id": target, **result}
