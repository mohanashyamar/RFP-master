"""
api/routes/projects.py
----------------------
RAG Studio project CRUD, validation, apply, and test search.
"""

from __future__ import annotations

import json
from typing import Annotated, Any

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from api.errors import raise_from_exception
from pydantic import BaseModel, Field

from local_rag.compatibility import (
    default_stack_id,
    list_stacks_for_ui,
    probe_model,
    resolve_user_status,
    validate_project,
)
from local_rag.compatibility.types import CompatibilityIssue
from local_rag.project import (
    ProjectManifest,
    apply_project,
    delete_project,
    duplicate_project,
    export_to_app,
    list_projects,
    load_manifest,
    new_project_manifest,
    save_manifest,
    set_search_stack,
)
from local_rag.project.io import dumps_manifest
from local_rag.project.mcp_snippet import build_mcp_snippet, mcp_snippet_text
from api.services.project_connector import run_folder_connector
from api.services.project_preview import preview_upload_file
from api.services.project_search import run_test_search
from api.services.project_troubleshoot import troubleshoot_search
from local_rag.project.manifest import validate_project_id
from local_rag.workspace.project_factory import (
    list_archived_projects,
    restore_collection_project,
)
from local_rag import vectorstore
from local_rag.logger import log, log_context
from api.constants import PROJECT_NOT_FOUND_DETAIL
from api.deps.org_scope import require_project_in_org
from api.models import SearchRequest
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_500,
    RESPONSE_503,
)

router = APIRouter(prefix="/api/projects", tags=["projects"])

ScopedProjectId = Annotated[str, Depends(require_project_in_org)]


class CreateProjectRequest(BaseModel):
    project_id: str = Field(..., min_length=1, max_length=64)
    display_name: str | None = None
    search_stack: str | None = None
    template: str | None = None


class UpdateProjectRequest(BaseModel):
    display_name: str | None = None
    search_stack: str | None = None
    corpus: dict[str, Any] | None = None
    ingest: dict[str, Any] | None = None
    chunking: dict[str, Any] | None = None


class StackRequest(BaseModel):
    search_stack: str


class DuplicateRequest(BaseModel):
    new_project_id: str = Field(..., min_length=1, max_length=64)
    display_name: str | None = None


class IssueResponse(BaseModel):
    code: str
    severity: str
    message: str
    remediation: str


def _issue_to_response(issue: CompatibilityIssue) -> IssueResponse:
    return IssueResponse(
        code=issue.code,
        severity=issue.severity,
        message=issue.message,
        remediation=issue.remediation,
    )


def _manifest_summary(manifest: ProjectManifest) -> dict[str, Any]:
    raw = manifest.to_dict()
    issues = validate_project(raw)
    fp = manifest.index_fingerprint if isinstance(manifest.index_fingerprint, dict) else {}
    indexed_chunks = int(fp.get("chunk_count") or 0) if fp else 0
    return {
        "project_id": manifest.project_id,
        "display_name": manifest.display_name,
        "search_stack": manifest.search_stack,
        "status": resolve_user_status(issues),
        "has_index": manifest.index_fingerprint is not None,
        "indexed_chunks": indexed_chunks,
    }


@router.get("/stacks")
async def get_search_stacks() -> dict[str, Any]:
    return {"stacks": list_stacks_for_ui(), "default_stack_id": default_stack_id()}


@router.get("/inference-presets")
async def get_inference_presets() -> dict[str, Any]:
    from local_rag.inference.presets import list_inference_presets_for_api

    return {"presets": list_inference_presets_for_api()}


@router.get("/archived")
async def get_archived_projects() -> dict[str, Any]:
    return {"archived": list_archived_projects()}


@router.post("/{project_id}/restore", responses=merge_responses(RESPONSE_404, RESPONSE_409, RESPONSE_500))
async def restore_project(project_id: ScopedProjectId) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        try:
            restore_collection_project(project_id)
        except FileNotFoundError as exc:
            log.warning(f"Restore project not found {project_id}: {exc}")
            raise_from_exception(exc, status_code=404, fallback_detail="Request could not be processed.")
        except FileExistsError as exc:
            log.warning(f"Restore project conflict {project_id}: {exc}")
            raise_from_exception(exc, status_code=409, fallback_detail="Request could not be processed.")
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=500, detail="Restore failed.")
        return {"ok": True, "project": _manifest_summary(manifest)}


@router.get("/{project_id}/metadata-values", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def get_metadata_values(project_id: ScopedProjectId, field: str) -> dict[str, Any]:
    from local_rag.index import operations as index_ops
    from local_rag.project.loader import apply_project

    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    apply_project(manifest)
    allowed = {"team", "doc_year", "corpus_type", "business_unit", "source", "doc_type"}
    if field not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported field. Allowed: {', '.join(sorted(allowed))}",
        )
    values = index_ops.list_metadata_values(field)
    return {"project_id": project_id, "field": field, "values": values}


@router.get("")
async def get_projects(
    org_id: str | None = None,
) -> dict[str, Any]:
    from local_rag.project.context import get_active_project_id
    from api.services.project_runtime import get_registry
    from api.deps.api_key_scope import assert_caller_may_access_org
    from local_rag.org.context import get_active_org_id
    from local_rag.workspace.org import project_ids_for_org

    filter_org = org_id or get_active_org_id()
    allowed: set[str] | None = None
    if filter_org:
        assert_caller_may_access_org(filter_org)
        allowed = set(project_ids_for_org(filter_org))
    items = []
    for pid in list_projects():
        if allowed is not None and pid not in allowed:
            continue
        manifest = load_manifest(pid)
        if manifest:
            items.append(_manifest_summary(manifest))
    return {
        "projects": items,
        "active_project_id": get_active_project_id(),
        "running_project_ids": get_registry().list_running(),
        "org_id": filter_org,
    }


@router.post("", responses=merge_responses(RESPONSE_400, RESPONSE_409))
async def create_project(req: CreateProjectRequest) -> dict[str, Any]:
    with log_context(project_id=req.project_id, phase="studio"):
        try:
            validate_project_id(req.project_id)
        except ValueError as exc:
            log.warning(f"Invalid project_id={req.project_id!r}: {exc}")
            raise_from_exception(exc, status_code=400, fallback_detail="Request could not be processed.")
        if load_manifest(req.project_id) is not None:
            raise HTTPException(status_code=409, detail="Project already exists.")
        manifest = new_project_manifest(
            req.project_id,
            display_name=req.display_name,
            search_stack=req.search_stack,
        )
        save_manifest(manifest)
        log.info(f"Project created stack={manifest.search_stack}")
        return {"project": manifest.to_dict(), "summary": _manifest_summary(manifest)}


@router.get("/{project_id}", responses=RESPONSE_404)
async def get_project(project_id: ScopedProjectId) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    raw = manifest.to_dict()
    issues = validate_project(raw)
    return {
        "project": raw,
        "summary": _manifest_summary(manifest),
        "issues": [_issue_to_response(i) for i in issues],
        "status": resolve_user_status(issues),
    }


@router.delete("/{project_id}", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def remove_project(project_id: ScopedProjectId, hard: bool = True) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        if load_manifest(project_id) is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        try:
            delete_project(project_id, hard=hard)
        except ValueError as exc:
            log.warning(f"Delete project failed {project_id}: {exc}")
            raise_from_exception(exc, status_code=400, fallback_detail="Request could not be processed.")
        log.info(f"Project deleted hard={hard}")
        return {"ok": True, "project_id": project_id}


@router.patch("/{project_id}", responses=RESPONSE_404)
async def update_project(project_id: ScopedProjectId, req: UpdateProjectRequest) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        if req.display_name is not None:
            manifest.display_name = req.display_name
        if req.search_stack is not None:
            set_search_stack(manifest, req.search_stack)
        if req.corpus is not None:
            manifest.corpus = req.corpus
        if req.ingest is not None:
            manifest.ingest = req.ingest
        if req.chunking is not None:
            manifest.chunking = req.chunking
        save_manifest(manifest)
        log.info("Project updated")
        return {"project": manifest.to_dict(), "summary": _manifest_summary(manifest)}


@router.post("/{project_id}/stack", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def update_stack(project_id: ScopedProjectId, req: StackRequest) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        try:
            set_search_stack(manifest, req.search_stack)
        except ValueError as exc:
            log.warning(f"Set search stack failed {project_id} stack={req.search_stack}: {exc}")
            raise_from_exception(exc, status_code=400, fallback_detail="Request could not be processed.")
        save_manifest(manifest)
        raw = manifest.to_dict()
        issues = validate_project(raw)
        codes = [i.code for i in issues]
        log.info(f"Search stack set to {req.search_stack} issues={codes}")
        return {
            "project": raw,
            "status": resolve_user_status(issues),
            "issues": [_issue_to_response(i) for i in issues],
        }


@router.get("/{project_id}/compatibility", responses=RESPONSE_404)
async def get_compatibility(project_id: ScopedProjectId) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    issues = validate_project(manifest.to_dict())
    return {
        "status": resolve_user_status(issues),
        "issues": [_issue_to_response(i) for i in issues],
    }


@router.post("/{project_id}/apply", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def apply_project_route(project_id: ScopedProjectId) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        issues = apply_project(manifest, sync_process_runtime=True)
        blocking = [i for i in issues if i.severity == "block"]
        if blocking:
            codes = [i.code for i in blocking]
            log.warning(f"Apply blocked codes={codes}")
            raise HTTPException(
                status_code=400,
                detail=json.dumps(
                    {
                        "status": resolve_user_status(issues),
                        "issues": [_issue_to_response(i).model_dump() for i in blocking],
                    }
                ),
            )
        log.info(f"Project applied status={resolve_user_status(issues)}")
        from local_rag import vectorstore
        try:
            from local_rag.index import operations as index_ops
            index_ops.reload_store()
        except Exception as exc:
            log.warning(f"Vectorstore reload after apply failed: {exc}")
        return {
            "ok": True,
            "status": resolve_user_status(issues),
            "issues": [_issue_to_response(i) for i in issues],
            "restart_required": resolve_user_status(issues) == "restart_required",
            "index_cleared": any(i.code == "INDEX_CLEARED" for i in issues),
        }


@router.post("/{project_id}/test-search", responses=merge_responses(RESPONSE_404, RESPONSE_503))
async def test_search(project_id: ScopedProjectId, req: SearchRequest) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        log.info(f"Test search query_len={len(req.query)}")
        result = run_test_search(project_id, req)
        log.info(f"Test search done hits={result.get('total_found', 0)}")
        return result


@router.post("/{project_id}/export", responses=merge_responses(RESPONSE_404, RESPONSE_409))
async def export_project(project_id: ScopedProjectId, app_name: str | None = None) -> dict[str, str]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        try:
            dest = export_to_app(manifest, app_name=app_name)
        except FileExistsError as exc:
            log.warning(f"Export project conflict {project_id}: {exc}")
            raise_from_exception(exc, status_code=409, fallback_detail="Request could not be processed.")
        log.info(f"Project exported to {dest.name}")
        return {"path": str(dest), "app_name": dest.name}


@router.post("/model-probe")
async def probe_model_route(model_id: str) -> dict[str, Any]:
    result = probe_model(model_id)
    return result.to_dict()


@router.post("/{project_id}/duplicate", responses=merge_responses(RESPONSE_400, RESPONSE_404, RESPONSE_409))
async def duplicate_project_route(project_id: ScopedProjectId, req: DuplicateRequest) -> dict[str, Any]:
    with log_context(project_id=req.new_project_id, phase="studio"):
        try:
            manifest = duplicate_project(
                project_id,
                req.new_project_id,
                display_name=req.display_name,
            )
        except FileNotFoundError as exc:
            log.warning(f"Duplicate project source not found {project_id}: {exc}")
            raise_from_exception(exc, status_code=404, fallback_detail="Request could not be processed.")
        except FileExistsError as exc:
            log.warning(f"Duplicate project conflict {req.new_project_id}: {exc}")
            raise_from_exception(exc, status_code=409, fallback_detail="Request could not be processed.")
        except ValueError as exc:
            log.warning(f"Duplicate project failed {project_id}→{req.new_project_id}: {exc}")
            raise_from_exception(exc, status_code=400, fallback_detail="Request could not be processed.")
        log.info(f"Project duplicated from {project_id}")
        return {"project": manifest.to_dict(), "summary": _manifest_summary(manifest)}


class FolderConnectorRequest(BaseModel):
    source_path: str
    clean_first: bool = False
    sweep_removed_sources: bool = False


@router.post("/{project_id}/connector/folder", responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_409, RESPONSE_503))
async def connector_folder(project_id: ScopedProjectId, req: FolderConnectorRequest) -> dict[str, Any]:
    """Stage files from an allowlisted folder, then start ingest (same as upload + index)."""
    from api.routes.project_ingest import project_folder_ingest_runner

    with log_context(project_id=project_id, phase="studio"):
        job, lock, run_ingest = project_folder_ingest_runner(project_id)
        return run_folder_connector(
            project_id,
            source_path=req.source_path,
            clean_first=req.clean_first,
            sweep_removed_sources=req.sweep_removed_sources,
            run_ingest=run_ingest,
            job_lock=lock,
            job_state=job,
            project_not_found_detail=PROJECT_NOT_FOUND_DETAIL,
        )


@router.post("/{project_id}/preview", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def preview_upload(
    project_id: ScopedProjectId,
    file: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    try:
        return await preview_upload_file(project_id, file)
    except HTTPException:
        raise
    except ValueError as exc:
        log.warning(f"Preview upload failed {project_id} file={file.filename!r}: {exc}")
        raise_from_exception(exc, status_code=400, fallback_detail="Request could not be processed.")


@router.get("/{project_id}/troubleshoot", responses=RESPONSE_404)
async def troubleshoot_search_route(project_id: ScopedProjectId, q: str = "") -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        log.info(f"Troubleshoot query_len={len(q)}")
        return troubleshoot_search(project_id, q)


@router.get("/{project_id}/mcp-snippet", responses=RESPONSE_404)
async def get_mcp_snippet(project_id: ScopedProjectId) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    return {
        "snippet": build_mcp_snippet(manifest),
        "text": mcp_snippet_text(manifest),
    }


@router.get("/{project_id}/manifest", responses=RESPONSE_404)
async def get_manifest_it(project_id: ScopedProjectId) -> dict[str, Any]:
    """IT / operator manifest view (not shown in consumer wizard by default)."""
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    return {
        "project_id": project_id,
        "text": dumps_manifest(manifest.to_dict()),
        "project": manifest.to_dict(),
    }
