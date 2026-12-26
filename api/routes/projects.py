"""
api/routes/projects.py
----------------------
RAG Studio project CRUD, validation, apply, and test search.
"""

from __future__ import annotations

import json
from typing import Annotated, Any

from pathlib import Path

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile

from api.errors import raise_from_exception
from pydantic import BaseModel, Field

from local_rag.compatibility import (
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
    set_project_models,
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
from local_rag.security.request_principal import get_request_principal
from api.constants import PROJECT_NOT_FOUND_DETAIL
from api.deps.admin import require_platform_admin
from api.deps.org_role import require_api_authenticated
from api.deps.org_scope import (
    ProjectOrgScope,
    require_project_admin_in_org,
    require_project_in_org,
    require_project_member_in_org,
    require_project_org_scope_for_member,
    require_project_org_scope_for_reader,
    require_project_reader_in_org,
)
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
ScopedProjectReaderId = Annotated[str, Depends(require_project_reader_in_org)]
ScopedProjectMemberId = Annotated[str, Depends(require_project_member_in_org)]
ScopedProjectAdminId = Annotated[str, Depends(require_project_admin_in_org)]
ScopedProjectOrgScope = Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)]
ScopedProjectReaderOrgScope = Annotated[
    ProjectOrgScope,
    Depends(require_project_org_scope_for_reader),
]


class CreateProjectRequest(BaseModel):
    project_id: str = Field(..., min_length=1, max_length=64)
    display_name: str | None = None
    embedding_model: str | None = None
    reranker_model: str | None = None
    chunk_tokens: int | None = None
    overlap_tokens: int | None = None
    template: str | None = None


class UpdateProjectRequest(BaseModel):
    display_name: str | None = None
    embedding_model: str | None = None
    reranker_model: str | None = None
    chunk_tokens: int | None = None
    overlap_tokens: int | None = None
    corpus: dict[str, Any] | None = None
    ingest: dict[str, Any] | None = None
    chunking: dict[str, Any] | None = None
    force_reindex: bool = False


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


def _require_active_catalog_repo_id(repo_id: str, *, model_class: str) -> None:
    from local_rag.compatibility.catalog import get_model_spec
    from local_rag.db.model_catalog_store import get_catalog_row_by_repo_id, is_model_catalog_enabled
    from local_rag.db.model_catalog_types import ModelClass

    repo_id = repo_id.strip()
    if not repo_id:
        raise HTTPException(status_code=400, detail="Model repo_id is required.")
    mc = ModelClass(model_class)
    if is_model_catalog_enabled():
        row = get_catalog_row_by_repo_id(repo_id, model_class=mc, active_only=True)
        if row is None:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown or inactive {model_class} model: {repo_id}",
            )
        return
    if get_model_spec(repo_id) is None:
        raise HTTPException(status_code=400, detail=f"Unknown model: {repo_id}")


def _apply_model_fields(manifest: ProjectManifest, req: CreateProjectRequest | UpdateProjectRequest) -> None:
    if req.embedding_model is not None:
        _require_active_catalog_repo_id(req.embedding_model, model_class="offline_embedding")
    if req.reranker_model is not None:
        _require_active_catalog_repo_id(req.reranker_model, model_class="offline_reranking")
    set_project_models(
        manifest,
        embedding_model=req.embedding_model,
        reranker_model=req.reranker_model,
        chunk_tokens=req.chunk_tokens,
        overlap_tokens=req.overlap_tokens,
    )


def _manifest_summary(manifest: ProjectManifest) -> dict[str, Any]:
    raw = manifest.to_dict()
    issues = validate_project(raw)
    fp = manifest.index_fingerprint if isinstance(manifest.index_fingerprint, dict) else {}
    indexed_chunks = int(fp.get("chunk_count") or 0) if fp else 0
    rerank = (manifest.retrieval.get("rerank") or {}) if isinstance(manifest.retrieval, dict) else {}
    prose = (manifest.chunking.get("prose") or {}) if isinstance(manifest.chunking, dict) else {}
    return {
        "project_id": manifest.project_id,
        "display_name": manifest.display_name,
        "embedding_model": manifest.embedding.get("model"),
        "reranker_model": rerank.get("model"),
        "chunk_tokens": prose.get("chunk_tokens"),
        "overlap_tokens": prose.get("overlap_tokens"),
        "status": resolve_user_status(issues),
        "has_index": manifest.index_fingerprint is not None,
        "indexed_chunks": indexed_chunks,
    }


@router.get("/archived", responses=RESPONSE_403)
async def get_archived_projects(
    org_id: str | None = None,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> dict[str, Any]:
    from api.deps.api_key_scope import assert_caller_may_access_org
    from local_rag.org.context import get_active_org_id
    from local_rag.workspace.org import project_ids_for_org

    filter_org = (org_id or x_org_id or get_active_org_id() or "").strip() or None
    allowed: set[str] | None = None
    if filter_org:
        assert_caller_may_access_org(filter_org)
        allowed = set(project_ids_for_org(filter_org))
    else:
        require_platform_admin()
    archived = list_archived_projects()
    if allowed is not None:
        archived = [
            item
            for item in archived
            if (item.get("project_id") if isinstance(item, dict) else item) in allowed
        ]
    return {"archived": archived}


@router.post("/{project_id}/restore", responses=merge_responses(RESPONSE_404, RESPONSE_409, RESPONSE_500))
async def restore_project(project_id: ScopedProjectMemberId) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        try:
            restore_collection_project(project_id)
        except FileNotFoundError as exc:
            log.warning("Restore project not found project_id=%s error=%s", project_id, exc)
            raise_from_exception(exc, status_code=404)
        except FileExistsError as exc:
            log.warning("Restore project conflict project_id=%s error=%s", project_id, exc)
            raise_from_exception(exc, status_code=409)
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=500, detail="Restore failed.")
        log.info("Project restored project_id=%s", project_id)
        return {"ok": True, "project": _manifest_summary(manifest)}


@router.get("/{project_id}/metadata-values", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def get_metadata_values(project_id: ScopedProjectReaderId, field: str) -> dict[str, Any]:
    from local_rag.index import operations as index_ops
    from local_rag.org.context import get_active_org_id
    from local_rag.org.runtime import manifest_with_resolved_index
    from local_rag.project_scope import project_runtime_scope

    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    allowed = {"team", "doc_year", "corpus_type", "business_unit", "source", "doc_type"}
    if field not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported field. Allowed: {', '.join(sorted(allowed))}",
        )
    active_org = get_active_org_id()
    scoped_manifest = manifest_with_resolved_index(manifest, active_org) if active_org else manifest
    if scoped_manifest.index or active_org:
        with project_runtime_scope(scoped_manifest):
            values = index_ops.list_metadata_values(field)
    else:
        from local_rag.project.context import scoped_project_id

        with scoped_project_id(project_id):
            values = index_ops.list_metadata_values(field)
    return {"project_id": project_id, "field": field, "values": values}


@router.get("")
async def get_projects(
    org_id: str | None = None,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> dict[str, Any]:
    from local_rag.project.context import get_active_project_id
    from api.services.project_runtime import get_registry
    from api.deps.api_key_scope import assert_caller_may_access_org
    from local_rag.org.context import get_active_org_id
    from local_rag.workspace.org import project_ids_for_org

    filter_org = (org_id or x_org_id or get_active_org_id() or "").strip() or None
    allowed: set[str] | None = None
    if filter_org:
        assert_caller_may_access_org(filter_org)
        allowed = set(project_ids_for_org(filter_org))
    else:
        require_platform_admin()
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


@router.post("", responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_409))
async def create_project(
    req: CreateProjectRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    with log_context(project_id=req.project_id, phase="studio"):
        try:
            validate_project_id(req.project_id)
        except ValueError as exc:
            log.warning("Invalid project_id=%r error=%s", req.project_id, exc)
            raise_from_exception(exc, status_code=400)
        if load_manifest(req.project_id) is not None:
            raise HTTPException(status_code=409, detail="Project already exists.")
        from local_rag.org.storage import assert_no_collection_name_collision

        try:
            assert_no_collection_name_collision(req.project_id, list_projects())
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if req.embedding_model is not None:
            _require_active_catalog_repo_id(req.embedding_model, model_class="offline_embedding")
        if req.reranker_model is not None:
            _require_active_catalog_repo_id(req.reranker_model, model_class="offline_reranking")
        manifest = new_project_manifest(
            req.project_id,
            display_name=req.display_name,
            embedding_model=req.embedding_model,
            reranker_model=req.reranker_model,
        )
        if req.chunk_tokens is not None or req.overlap_tokens is not None:
            set_project_models(
                manifest,
                chunk_tokens=req.chunk_tokens,
                overlap_tokens=req.overlap_tokens,
            )
        save_manifest(manifest)
        principal = get_request_principal()
        actor = getattr(principal, "user_id", None) if principal else None
        log.info(
            "Project created project_id=%s embed=%s rerank=%s actor=%s",
            req.project_id,
            manifest.embedding.get("model"),
            (manifest.retrieval.get("rerank") or {}).get("model"),
            actor or "api-key",
        )
        return {"project": manifest.to_dict(), "summary": _manifest_summary(manifest)}


@router.get("/{project_id}", responses=RESPONSE_404)
async def get_project(project_id: ScopedProjectReaderId) -> dict[str, Any]:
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


@router.delete("/{project_id}", responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404))
async def remove_project(project_id: ScopedProjectAdminId, hard: bool = True) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        if load_manifest(project_id) is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        principal = get_request_principal()
        actor = getattr(principal, "user_id", None) if principal else None
        try:
            delete_project(project_id, hard=hard)
        except ValueError as exc:
            log.warning("Delete project failed project_id=%s error=%s", project_id, exc)
            raise_from_exception(exc, status_code=400)
        log.info("Project deleted project_id=%s hard=%s actor=%s", project_id, hard, actor or "api-key")
        return {"ok": True, "project_id": project_id}


@router.patch("/{project_id}", responses=merge_responses(RESPONSE_404, RESPONSE_409))
async def update_project(project_id: ScopedProjectMemberId, req: UpdateProjectRequest) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        if req.display_name is not None:
            manifest.display_name = req.display_name
        model_fields = (
            req.embedding_model,
            req.reranker_model,
            req.chunk_tokens,
            req.overlap_tokens,
        )
        if req.embedding_model is not None and not req.force_reindex:
            fp = manifest.index_fingerprint if isinstance(manifest.index_fingerprint, dict) else {}
            prev_model = str(fp.get("embedding_model") or "").strip()
            chunk_count = int(fp.get("chunk_count") or 0)
            new_model = req.embedding_model.strip()
            if prev_model and new_model and prev_model != new_model and chunk_count > 0:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Collection already has {chunk_count} indexed chunk(s) built with "
                        f"{prev_model!r}. Switching to {new_model!r} requires re-indexing; "
                        "pass force_reindex=true to confirm."
                    ),
                )
        if any(v is not None for v in model_fields):
            _apply_model_fields(manifest, req)
        if req.corpus is not None:
            manifest.corpus = req.corpus
        if req.ingest is not None:
            manifest.ingest = req.ingest
        if req.chunking is not None:
            manifest.chunking = req.chunking
        save_manifest(manifest)
        raw = manifest.to_dict()
        issues = validate_project(raw)
        principal = get_request_principal()
        actor = getattr(principal, "user_id", None) if principal else None
        changed = [
            f
            for f in (
                "display_name",
                "embedding_model",
                "reranker_model",
                "chunk_tokens",
                "overlap_tokens",
                "corpus",
                "ingest",
                "chunking",
            )
            if getattr(req, f) is not None
        ]
        log.info("Project updated project_id=%s fields=%s actor=%s", project_id, changed, actor or "api-key")
        return {
            "project": raw,
            "summary": _manifest_summary(manifest),
            "status": resolve_user_status(issues),
            "issues": [_issue_to_response(i) for i in issues],
        }


@router.get("/{project_id}/compatibility", responses=RESPONSE_404)
async def get_compatibility(project_id: ScopedProjectReaderId) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    issues = validate_project(manifest.to_dict())
    return {
        "status": resolve_user_status(issues),
        "issues": [_issue_to_response(i) for i in issues],
    }


@router.post("/{project_id}/apply", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def apply_project_route(project_id: ScopedProjectMemberId) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        issues = apply_project(manifest, sync_process_runtime=True)
        blocking = [i for i in issues if i.severity == "block"]
        if blocking:
            codes = [i.code for i in blocking]
            log.warning("Apply blocked project_id=%s codes=%s", project_id, codes)
            raise HTTPException(
                status_code=400,
                detail=json.dumps(
                    {
                        "status": resolve_user_status(issues),
                        "issues": [_issue_to_response(i).model_dump() for i in blocking],
                    }
                ),
            )
        log.info("Project applied project_id=%s status=%s", project_id, resolve_user_status(issues))
        from local_rag import vectorstore
        try:
            from local_rag.index import operations as index_ops
            index_ops.reload_store()
        except Exception as exc:
            log.warning("Vectorstore reload after apply failed project_id=%s error=%s", project_id, exc)
        return {
            "ok": True,
            "status": resolve_user_status(issues),
            "issues": [_issue_to_response(i) for i in issues],
            "restart_required": resolve_user_status(issues) == "restart_required",
            "index_cleared": any(i.code == "INDEX_CLEARED" for i in issues),
        }


@router.post("/{project_id}/test-search", responses=merge_responses(RESPONSE_404, RESPONSE_503))
async def test_search(project_id: ScopedProjectReaderId, req: SearchRequest) -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        log.debug("Test search project_id=%s query_len=%d", project_id, len(req.query))
        result = run_test_search(project_id, req)
        log.debug("Test search done project_id=%s hits=%d", project_id, result.get("total_found", 0))
        return result


@router.post("/{project_id}/export", responses=merge_responses(RESPONSE_404, RESPONSE_409))
async def export_project(project_id: ScopedProjectMemberId, app_name: str | None = None) -> dict[str, str]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        try:
            dest = export_to_app(manifest, app_name=app_name)
        except FileExistsError as exc:
            log.warning("Export project conflict project_id=%s error=%s", project_id, exc)
            raise_from_exception(exc, status_code=409)
        log.info("Project exported project_id=%s dest=%s", project_id, dest.name)
        return {"path": str(dest), "app_name": dest.name}


@router.post("/model-probe")
async def probe_model_route(model_id: str) -> dict[str, Any]:
    result = probe_model(model_id)
    return result.to_dict()


@router.post("/{project_id}/duplicate", responses=merge_responses(RESPONSE_400, RESPONSE_404, RESPONSE_409))
async def duplicate_project_route(project_id: ScopedProjectMemberId, req: DuplicateRequest) -> dict[str, Any]:
    with log_context(project_id=req.new_project_id, phase="studio"):
        from local_rag.org.storage import assert_no_collection_name_collision

        try:
            assert_no_collection_name_collision(req.new_project_id, list_projects())
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        try:
            manifest = duplicate_project(
                project_id,
                req.new_project_id,
                display_name=req.display_name,
            )
        except FileNotFoundError as exc:
            log.warning("Duplicate project source not found src=%s error=%s", project_id, exc)
            raise_from_exception(exc, status_code=404)
        except FileExistsError as exc:
            log.warning("Duplicate project conflict new_id=%s error=%s", req.new_project_id, exc)
            raise_from_exception(exc, status_code=409)
        except ValueError as exc:
            log.warning("Duplicate project failed src=%s dst=%s error=%s", project_id, req.new_project_id, exc)
            raise_from_exception(exc, status_code=400)
        log.info("Project duplicated src=%s dst=%s", project_id, req.new_project_id)
        return {"project": manifest.to_dict(), "summary": _manifest_summary(manifest)}


class FolderConnectorRequest(BaseModel):
    source_path: str
    clean_first: bool = False
    sweep_removed_sources: bool = False


@router.post("/{project_id}/connector/folder", responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_409, RESPONSE_503))
async def connector_folder(
    project_id: str,
    scope: ScopedProjectOrgScope,
    req: FolderConnectorRequest,
) -> dict[str, Any]:
    """Stage files from an allowlisted folder, then start ingest (same as upload + index)."""
    from api.routes.project_ingest import project_folder_ingest_runner

    with log_context(project_id=project_id, phase="studio"):
        job, lock, run_ingest = project_folder_ingest_runner(project_id, org_id=scope.org_id)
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
    project_id: ScopedProjectMemberId,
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
        log.warning("Preview upload failed project_id=%s file=%r error=%s", project_id, file.filename, exc)
        raise_from_exception(exc, status_code=400)


@router.get("/{project_id}/troubleshoot", responses=RESPONSE_404)
async def troubleshoot_search_route(project_id: ScopedProjectReaderId, q: str = "") -> dict[str, Any]:
    with log_context(project_id=project_id, phase="studio"):
        manifest = load_manifest(project_id)
        if manifest is None:
            raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
        log.debug("Troubleshoot project_id=%s query_len=%d", project_id, len(q))
        return troubleshoot_search(project_id, q)


@router.get("/{project_id}/mcp-snippet", responses=RESPONSE_404)
async def get_mcp_snippet(project_id: ScopedProjectReaderId) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    return {
        "snippet": build_mcp_snippet(manifest),
        "text": mcp_snippet_text(manifest),
    }


@router.get("/{project_id}/manifest", responses=RESPONSE_404)
async def get_manifest_it(project_id: ScopedProjectReaderId) -> dict[str, Any]:
    """IT / operator manifest view (not shown in consumer wizard by default)."""
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    return {
        "project_id": project_id,
        "text": dumps_manifest(manifest.to_dict()),
        "project": manifest.to_dict(),
    }
