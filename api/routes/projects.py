"""
api/routes/projects.py
----------------------
RAG Studio project CRUD, validation, apply, and test search.
"""

from __future__ import annotations

from typing import Any

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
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
from local_rag.project.preview import preview_file_chunks
from local_rag.project.troubleshoot import diagnose_empty_search
from local_rag.project.manifest import validate_project_id
from local_rag.workspace.project_factory import (
    list_archived_projects,
    restore_collection_project,
)
from local_rag import vectorstore
from local_rag.retrieval import execute_retrieval
from local_rag.logger import log, log_context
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

PROJECT_NOT_FOUND_DETAIL = "Project not found."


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
    return {
        "project_id": manifest.project_id,
        "display_name": manifest.display_name,
        "search_stack": manifest.search_stack,
        "status": resolve_user_status(issues),
        "has_index": manifest.index_fingerprint is not None,
    }


@router.get("/stacks")
async def get_search_stacks() -> dict[str, Any]:
    return {"stacks": list_stacks_for_ui(), "default_stack_id": default_stack_id()}


@router.get("/archived")
async def get_archived_projects() -> dict[str, Any]:
    return {"archived": list_archived_projects()}


@router.post("/{project_id}/restore", responses=merge_responses(RESPONSE_404, RESPONSE_409, RESPONSE_500))
async def restore_project(project_id: str) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        try:
            restore_collection_project(project_id)
        except FileNotFoundError as exc:
            log.warning(f"Restore project not found {project_id}: {exc}")
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except FileExistsError as exc:
            log.warning(f"Restore project conflict {project_id}: {exc}")
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=500, detail="Restore failed.")
        return {"ok": True, "project": _manifest_summary(manifest)}


@router.get("/{project_id}/metadata-values", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def get_metadata_values(project_id: str, field: str) -> dict[str, Any]:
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
async def get_projects() -> dict[str, Any]:
    from local_rag.project.context import get_active_project_id

    items = []
    for pid in list_projects():
        manifest = load_manifest(pid)
        if manifest:
            items.append(_manifest_summary(manifest))
    return {"projects": items, "active_project_id": get_active_project_id()}


@router.post("", responses=merge_responses(RESPONSE_400, RESPONSE_409))
async def create_project(req: CreateProjectRequest) -> dict[str, Any]:
    with log_context(project_id=req.project_id, phase="studio"):
        try:
            validate_project_id(req.project_id)
        except ValueError as exc:
            log.warning(f"Invalid project_id={req.project_id!r}: {exc}")
            raise HTTPException(status_code=400, detail=str(exc)) from exc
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
async def get_project(project_id: str) -> dict[str, Any]:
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
async def remove_project(project_id: str, hard: bool = True) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        if load_manifest(project_id) is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        try:
            delete_project(project_id, hard=hard)
        except ValueError as exc:
            log.warning(f"Delete project failed {project_id}: {exc}")
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        log.info(f"Project deleted hard={hard}")
        return {"ok": True, "project_id": project_id}


@router.patch("/{project_id}", responses=RESPONSE_404)
async def update_project(project_id: str, req: UpdateProjectRequest) -> dict[str, Any]:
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
async def update_stack(project_id: str, req: StackRequest) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        try:
            set_search_stack(manifest, req.search_stack)
        except ValueError as exc:
            log.warning(f"Set search stack failed {project_id} stack={req.search_stack}: {exc}")
            raise HTTPException(status_code=400, detail=str(exc)) from exc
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
async def get_compatibility(project_id: str) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    issues = validate_project(manifest.to_dict())
    return {
        "status": resolve_user_status(issues),
        "issues": [_issue_to_response(i) for i in issues],
    }


@router.post("/{project_id}/apply", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def apply_project_route(project_id: str) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        issues = apply_project(manifest, activate_bench=True)
        blocking = [i for i in issues if i.severity == "block"]
        if blocking:
            codes = [i.code for i in blocking]
            log.warning(f"Apply blocked codes={codes}")
            raise HTTPException(
                status_code=400,
                detail={
                    "status": resolve_user_status(issues),
                    "issues": [_issue_to_response(i).model_dump() for i in blocking],
                },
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
        }


@router.post("/{project_id}/test-search", responses=merge_responses(RESPONSE_404, RESPONSE_503))
async def test_search(project_id: str, req: SearchRequest) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        from local_rag import config as core_config
        from local_rag.runtime_config.state import request_manifest_context

        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        log.info(f"Test search query_len={len(req.query)}")
        with request_manifest_context(manifest):
            core_config.reload_runtime_config()
            vectorstore.load()
            if not vectorstore.is_ready():
                raise HTTPException(
                    status_code=503,
                    detail="Knowledge base is not ready. Add files and run indexing first.",
                )
            if vectorstore.status().chunk_count == 0:
                return {"query": req.query, "results": [], "total_found": 0}
            from local_rag.index.chroma_filters import build_chroma_where

            where = build_chroma_where(
                filter_source=req.filter_source,
                filter_doc_type=req.filter_doc_type,
                filter_team=req.filter_team,
                filter_doc_year=req.filter_doc_year,
                filter_corpus_type=req.filter_corpus_type,
                filter_business_unit=req.filter_business_unit,
            )
            outcome = execute_retrieval(
                query=req.query,
                max_results=req.max_results,
                where=where,
            )
            display = outcome.results if outcome.status == "ok" else []
            log.info(f"Test search done status={outcome.status} hits={len(display)}")
            return {
                "query": req.query,
                "status": outcome.status,
                "message": outcome.message,
                "total_found": len(display),
                "results": [
                    {
                        "document": r.document,
                        "source": r.source,
                        "score": r.rerank_score,
                    }
                    for r in display
                ],
            }


@router.post("/{project_id}/export", responses=merge_responses(RESPONSE_404, RESPONSE_409))
async def export_project(project_id: str, app_name: str | None = None) -> dict[str, str]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        try:
            dest = export_to_app(manifest, app_name=app_name)
        except FileExistsError as exc:
            log.warning(f"Export project conflict {project_id}: {exc}")
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        log.info(f"Project exported to {dest.name}")
        return {"path": str(dest), "app_name": dest.name}


@router.post("/model-probe")
async def probe_model_route(model_id: str, load_weights: bool = False) -> dict[str, Any]:
    result = probe_model(model_id, load_weights=load_weights)
    return result.to_dict()


@router.post("/{project_id}/duplicate", responses=merge_responses(RESPONSE_400, RESPONSE_404, RESPONSE_409))
async def duplicate_project_route(project_id: str, req: DuplicateRequest) -> dict[str, Any]:
    with log_context(project_id=req.new_project_id, phase="studio"):
        try:
            manifest = duplicate_project(
                project_id,
                req.new_project_id,
                display_name=req.display_name,
            )
        except FileNotFoundError as exc:
            log.warning(f"Duplicate project source not found {project_id}: {exc}")
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except FileExistsError as exc:
            log.warning(f"Duplicate project conflict {req.new_project_id}: {exc}")
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            log.warning(f"Duplicate project failed {project_id}→{req.new_project_id}: {exc}")
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        log.info(f"Project duplicated from {project_id}")
        return {"project": manifest.to_dict(), "summary": _manifest_summary(manifest)}


class FolderConnectorRequest(BaseModel):
    source_path: str
    clean_first: bool = False


def _connector_allowed_roots() -> list[Path]:
    import os

    raw = os.getenv("CONNECTOR_ALLOWED_ROOTS", "").strip()
    if not raw:
        return []
    return [Path(p.strip()).resolve() for p in raw.split(os.pathsep) if p.strip()]


def _path_under_connector_root(path: Path) -> bool:
    resolved = path.resolve()
    for root in _connector_allowed_roots():
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False


@router.post("/{project_id}/connector/folder", responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_409, RESPONSE_503))
async def connector_folder(project_id: str, req: FolderConnectorRequest) -> dict[str, Any]:
    """Stage files from an allowlisted folder, then start ingest (same as upload + index)."""
    import os
    import threading

    from local_rag.ingest.connectors.local_folder import stage_folder_to_staging
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
    from local_rag.project.context import resolve_uploads_dir
    from api.routes.ingest import _job, _lock, _run_job

    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        roots = _connector_allowed_roots()
        if not roots:
            raise HTTPException(
                status_code=503,
                detail="Folder sync is not enabled. Set CONNECTOR_ALLOWED_ROOTS on the server.",
            )
        source = Path(req.source_path).expanduser()
        if not source.is_dir():
            raise HTTPException(status_code=400, detail="Source path is not a directory.")
        if not _path_under_connector_root(source):
            raise HTTPException(status_code=403, detail="Source path is outside allowed connector roots.")
        apply_project(manifest, activate_bench=True)
        exts_raw = (manifest.corpus or {}).get("allowed_extensions") or []
        extensions = (
            frozenset(f".{str(e).lower().lstrip('.')}" for e in exts_raw)
            if exts_raw
            else None
        )
        staging = resolve_uploads_dir()
        staged = stage_folder_to_staging(source, staging, extensions=extensions)
        staged_paths = [str(p) for p in staged]
        if not staged_paths and not req.clean_first:
            raise HTTPException(status_code=400, detail="No supported files found in source folder.")
        with _lock:
            if _job["running"]:
                raise HTTPException(status_code=409, detail="Ingestion already running.")
        fmts = [e.lstrip(".") for e in (extensions or SUPPORTED_EXTENSIONS)]
        thread = threading.Thread(
            target=_run_job,
            args=(req.clean_first, fmts, staged_paths),
            daemon=True,
        )
        thread.start()
        log.info(f"Folder connector staged {len(staged_paths)} file(s) from {source}")
        return {"ok": True, "staged_count": len(staged_paths), "status": "ingest_started"}


@router.post("/{project_id}/preview", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def preview_upload(project_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    import tempfile
    suffix = Path(file.filename or "sample").suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await file.read())
        tmp_path = Path(tmp.name)
    try:
        previews = preview_file_chunks(tmp_path, max_chunks=3)
    except ValueError as exc:
        log.warning(f"Preview upload failed {project_id} file={file.filename!r}: {exc}")
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)
    return {"previews": previews}


@router.get("/{project_id}/troubleshoot", responses=RESPONSE_404)
async def troubleshoot_search(project_id: str, q: str = "") -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        apply_project(manifest, activate_bench=True)
        log.info(f"Troubleshoot query_len={len(q)}")
        return diagnose_empty_search(project_id, q)


@router.get("/{project_id}/mcp-snippet", responses=RESPONSE_404)
async def get_mcp_snippet(project_id: str) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    return {
        "snippet": build_mcp_snippet(manifest),
        "text": mcp_snippet_text(manifest),
    }


@router.get("/{project_id}/manifest", responses=RESPONSE_404)
async def get_manifest_it(project_id: str) -> dict[str, Any]:
    """IT / operator manifest view (not shown in consumer wizard by default)."""
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    return {
        "project_id": project_id,
        "text": dumps_manifest(manifest.to_dict()),
        "project": manifest.to_dict(),
    }
