"""
api/routes/workspace.py
-----------------------
Organization workspace: structure tree CRUD, scoped search, document explorer,
and streaming generate for RAG Studio.
"""

from __future__ import annotations
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_413,
    RESPONSE_415,
    RESPONSE_422,
    RESPONSE_500,
    RESPONSE_502,
    RESPONSE_503,
)


import json
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from api.errors import raise_from_exception
from api.deps.api_key_scope import assert_caller_may_access_org
from api.deps.org_scope import (
    resolve_authorized_org_admin_id,
    resolve_authorized_org_id,
    resolve_authorized_org_member_id,
    resolve_authorized_org_reader_id,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from api.models import ChunkResult
from local_rag.logger import log, log_context
from local_rag.security.request_principal import get_request_principal
from local_rag.tool_output_sanitize import sanitize_generation_answer
from local_rag.workspace import (
    add_node,
    build_structure_response,
    collection_project_ids_for_scope,
    delete_node,
    detach_node,
    load_workspace,
    move_node,
    update_node,
    update_organization,
    validate_workspace_issues,
)
from local_rag.workspace.schema import STORAGE_PROFILE_CATALOG, STORAGE_PROFILES
from local_rag.workspace.scoped_generate import (
    finalize_scoped_answer,
    prepare_scoped_generate,
    stream_scoped_answer,
)
from api.deps.workspace_explorer_query import (
    ExplorerFacetsQuery,
    ExplorerListQuery,
    explorer_facets_query,
    explorer_list_query,
)
from local_rag.workspace.explorer import (
    ExplorerListRequest,
    delete_scope_document,
    list_scope_documents,
    list_scope_facets,
)
from local_rag.org.isolation import OrgIsolationError
from local_rag.workspace.org import node_org_id

router = APIRouter(prefix="/api/workspace", tags=["workspace"])


def _assert_org_access_for_node(node_id: str) -> str:
    manifest = load_workspace()
    node = manifest.node_by_id(node_id)
    if node is None:
        raise HTTPException(status_code=404, detail=f"Structure node not found: {node_id}")
    org_id = node_org_id(node, manifest)
    if not org_id:
        raise HTTPException(status_code=400, detail="Cannot resolve organization for structure node.")
    assert_caller_may_access_org(org_id)
    from api.deps.org_role import require_org_admin

    require_org_admin(org_id)
    return org_id


class CreateNodeRequest(BaseModel):
    type: str = Field(..., min_length=1, max_length=32)
    display_name: str = Field(..., min_length=1, max_length=128)
    parent_id: str
    project_id: str | None = None
    embedding_model: str | None = None
    reranker_model: str | None = None


class UpdateNodeRequest(BaseModel):
    display_name: str | None = None
    default_tags: dict[str, str] | None = None
    sort_order: int | None = None
    permissions: dict[str, Any] | None = None


class MoveNodeRequest(BaseModel):
    parent_id: str | None = None
    sort_order: int | None = None


class DeleteNodeRequest(BaseModel):
    cascade: bool = False
    hard_project: bool = False


class UpdateOrganizationRequest(BaseModel):
    display_name: str | None = None
    storage_profile: str | None = None


class ScopedSearchRequest(BaseModel):
    query: str
    scope_node_id: str
    max_results: int = Field(default=5, ge=1, le=20)
    filter_source: str | None = None
    filter_doc_type: str | None = None
    filter_team: str | None = None
    filter_doc_year: str | None = None
    filter_corpus_type: str | None = None
    filter_business_unit: str | None = None


class ScopedGenerateRequest(BaseModel):
    question: str
    scope_node_id: str
    max_results: int = Field(default=5, ge=1, le=20)
    filter_source: str | None = None
    filter_doc_type: str | None = None
    filter_team: str | None = None
    filter_doc_year: str | None = None
    filter_corpus_type: str | None = None
    filter_business_unit: str | None = None


def _scoped_generate_payload(
    req: ScopedGenerateRequest,
    ctx,
    answer: str | None,
    *,
    generation_ms: float,
) -> dict[str, Any]:
    hits = ctx.search_outcome.hits
    sources = list({hit.result.source for hit in hits})
    from local_rag.generation.status import resolve_generation_api_status

    safe_answer = sanitize_generation_answer(answer)
    return {
        "question": req.question,
        "answer": safe_answer,
        "sources": sources,
        "results": [
            {
                **ChunkResult.from_search_result(hit.result).model_dump(),
                "project_id": hit.project_id,
            }
            for hit in hits
        ],
        "status": resolve_generation_api_status(ctx.search_outcome.status, safe_answer),
        "message": ctx.search_outcome.message,
        "scope_node_id": req.scope_node_id,
        "project_ids": ctx.search_outcome.project_ids,
        "generator_project_id": ctx.plan.generator_project_id,
        "generator_display_name": ctx.plan.generator_display_name,
        "metadata": {
            "variant_count": ctx.retrieval_outcome.metadata.variant_count,
            "variant_failures": ctx.retrieval_outcome.metadata.variant_failures,
            "candidate_count": ctx.retrieval_outcome.metadata.candidate_count,
            "rerank_count": ctx.retrieval_outcome.metadata.rerank_count,
            "source_count": ctx.retrieval_outcome.metadata.source_count,
            "retrieval_ms": ctx.retrieval_outcome.metadata.total_ms,
            "rerank_ms": 0.0,
            "total_ms": ctx.retrieval_outcome.metadata.total_ms,
            "top_score": ctx.retrieval_outcome.metadata.top_score,
            "used_rescue": False,
            "generation_ms": generation_ms,
        },
    }


@router.post("/structure/sync")
async def sync_structure_projects(
    org_id: Annotated[str, Depends(resolve_authorized_org_admin_id)],
) -> dict[str, Any]:
    """Add workspace collection nodes for disk projects not yet linked."""
    from local_rag.workspace.sync_projects import sync_projects_into_workspace

    with log_context(phase="studio"):
        result = sync_projects_into_workspace(org_id=org_id)
        manifest = load_workspace()
        return {
            **result,
            "structure": build_structure_response(manifest, org_id=org_id),
        }


@router.get("/structure")
async def get_structure(
    org_id: Annotated[str, Depends(resolve_authorized_org_reader_id)],
) -> dict[str, Any]:
    with log_context(phase="studio"):
        from local_rag.workspace.structure_floating import list_unplaced_nodes
        from local_rag.workspace.validator import _validate_unplaced_nodes, validate_workspace_for_org

        manifest = load_workspace()
        issues = validate_workspace_for_org(manifest, org_id)
        issues_out = [i for i in issues if i.code != "WORKSPACE_UNPLACED_NODE"]
        issues_out.extend(_validate_unplaced_nodes(manifest, org_id=org_id))
        unplaced = list_unplaced_nodes(manifest, org_id=org_id)
        return {
            "structure": build_structure_response(manifest, org_id=org_id),
            "issues": [
                {"code": i.code, "severity": i.severity, "message": i.message}
                for i in issues_out
            ],
            "structure_complete": len(unplaced) == 0,
            "unplaced_count": len(unplaced),
            "unplaced_node_ids": [n.id for n in unplaced],
        }


@router.post("/structure/nodes", responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_409))
async def create_structure_node(req: CreateNodeRequest) -> dict[str, Any]:
    with log_context(phase="studio"):
        parent_org_id = _assert_org_access_for_node(req.parent_id)
        if req.project_id:
            from local_rag.org.storage import resolve_project_org_context

            existing_org, _ = resolve_project_org_context(req.project_id)
            if existing_org and existing_org != parent_org_id:
                raise HTTPException(
                    status_code=403,
                    detail="Project belongs to a different organization.",
                )
        try:
            _, node = add_node(
                node_type=req.type,
                display_name=req.display_name,
                parent_id=req.parent_id,
                project_id=req.project_id,
                embedding_model=req.embedding_model,
                reranker_model=req.reranker_model,
            )
        except FileExistsError as exc:
            log.warning("Structure node conflict type=%s parent=%s error=%s", req.type, req.parent_id, exc)
            raise_from_exception(exc, status_code=409)
        except ValueError as exc:
            log.warning("Structure node create failed type=%s parent=%s error=%s", req.type, req.parent_id, exc)
            raise_from_exception(exc, status_code=400)
        log.info("Structure node created type=%s node_id=%s parent=%s", req.type, node.id, req.parent_id)
        org_id = _assert_org_access_for_node(req.parent_id)
        manifest = load_workspace()
        return {"node": node.to_dict(), "structure": build_structure_response(manifest, org_id=org_id)}


@router.patch("/structure/nodes/{node_id}", responses=RESPONSE_400)
async def patch_structure_node(node_id: str, req: UpdateNodeRequest) -> dict[str, Any]:
    with log_context(phase="studio"):
        _assert_org_access_for_node(node_id)
        try:
            node = update_node(
                node_id,
                display_name=req.display_name,
                default_tags=req.default_tags,
                sort_order=req.sort_order,
                permissions=req.permissions,
            )
        except ValueError as exc:
            log.warning("Structure node patch failed node_id=%s error=%s", node_id, exc)
            raise_from_exception(exc, status_code=400)
        log.info("Structure node updated node_id=%s", node_id)
        org_id = _assert_org_access_for_node(node_id)
        manifest = load_workspace()
        return {"node": node.to_dict(), "structure": build_structure_response(manifest, org_id=org_id)}


@router.post("/structure/nodes/{node_id}/detach", responses=RESPONSE_400)
async def detach_structure_node(node_id: str) -> dict[str, Any]:
    with log_context(phase="studio"):
        _assert_org_access_for_node(node_id)
        try:
            node = detach_node(node_id)
        except ValueError as exc:
            log.warning("Structure node detach failed node_id=%s error=%s", node_id, exc)
            detail = str(exc)
            if "Ingest is running" in detail:
                raise HTTPException(status_code=409, detail=detail) from exc
            raise HTTPException(status_code=400, detail=detail) from exc
        except Exception as exc:
            log.exception("Structure node detach failed node=%s", node_id)
            raise_from_exception(
                exc,
                status_code=500,
                fallback_detail="Structure detach failed.",
            )
        log.info("Structure node detached node_id=%s", node_id)
        org_id = _assert_org_access_for_node(node_id)
        manifest = load_workspace()
        return {"node": node.to_dict(), "structure": build_structure_response(manifest, org_id=org_id)}


@router.post("/structure/nodes/{node_id}/move", responses=merge_responses(RESPONSE_400, RESPONSE_403))
async def move_structure_node(node_id: str, req: MoveNodeRequest) -> dict[str, Any]:
    with log_context(phase="studio"):
        source_org = _assert_org_access_for_node(node_id)
        if req.parent_id:
            target_org = _assert_org_access_for_node(req.parent_id)
            if target_org != source_org:
                raise HTTPException(
                    status_code=403,
                    detail="Cannot move a node across organization boundaries.",
                )
        try:
            node = move_node(node_id, parent_id=req.parent_id, sort_order=req.sort_order)
        except OrgIsolationError as exc:
            log.warning("Structure node cross-org move blocked node_id=%s parent=%s", node_id, req.parent_id)
            raise_from_exception(exc, status_code=403)
        except ValueError as exc:
            log.warning("Structure node move failed node_id=%s parent=%s error=%s", node_id, req.parent_id, exc)
            detail = str(exc)
            if "Ingest is running" in detail:
                raise HTTPException(status_code=409, detail=detail) from exc
            raise HTTPException(status_code=400, detail=detail) from exc
        except Exception as exc:
            log.exception("Structure node move failed node=%s parent=%s", node_id, req.parent_id)
            raise_from_exception(
                exc,
                status_code=500,
                fallback_detail="Structure move failed.",
            )
        log.info("Structure node moved node_id=%s parent=%s", node_id, req.parent_id)
        try:
            org_id = _assert_org_access_for_node(node_id)
            manifest = load_workspace()
            return {"node": node.to_dict(), "structure": build_structure_response(manifest, org_id=org_id)}
        except HTTPException:
            raise
        except Exception as exc:
            log.exception("Structure move response build failed node=%s", node_id)
            raise_from_exception(
                exc,
                status_code=500,
                fallback_detail="Structure move succeeded but response failed.",
            )


@router.delete("/structure/nodes/{node_id}", responses=RESPONSE_400)
async def remove_structure_node(
    node_id: str,
    cascade: bool = False,
    hard_project: bool = False,
) -> dict[str, Any]:
    with log_context(phase="studio"):
        org_id = _assert_org_access_for_node(node_id)
        try:
            removed = delete_node(node_id, cascade=cascade, hard_project=hard_project)
        except ValueError as exc:
            log.warning("Structure node delete failed node_id=%s error=%s", node_id, exc)
            detail = str(exc)
            if "not found" in detail.lower():
                raise HTTPException(status_code=404, detail=detail) from exc
            raise HTTPException(status_code=400, detail=detail) from exc
        log.info("Structure node deleted node_id=%s cascade=%s hard_project=%s removed_projects=%d", node_id, cascade, hard_project, len(removed))
        manifest = load_workspace()
        return {
            "removed_project_ids": removed,
            "structure": build_structure_response(manifest, org_id=org_id),
        }


@router.get("/storage-profiles")
async def get_storage_profiles() -> dict[str, Any]:
    return {"profiles": list(STORAGE_PROFILE_CATALOG), "default": "local"}


@router.patch("/organization", responses=RESPONSE_400)
async def patch_organization(
    req: UpdateOrganizationRequest,
    org_id: Annotated[str, Depends(resolve_authorized_org_admin_id)],
) -> dict[str, Any]:
    with log_context(phase="studio"):
        if req.storage_profile is not None and req.storage_profile not in STORAGE_PROFILES:
            raise HTTPException(status_code=400, detail="Unknown storage profile.")
        org = update_organization(
            display_name=req.display_name,
            storage_profile=req.storage_profile,
            org_id=org_id,
        )
        manifest = load_workspace()
        return {"organization": org, "structure": build_structure_response(manifest, org_id=org_id)}


@router.post("/search", responses=RESPONSE_400)
async def scoped_search(
    req: ScopedSearchRequest,
    org_id: Annotated[str, Depends(resolve_authorized_org_reader_id)],
) -> dict[str, Any]:
    """Search across all collection projects under a structure node."""
    from local_rag.index.chroma_filters import build_chroma_where
    from local_rag.workspace.scoped_search import execute_scoped_search

    with log_context(phase="studio"):
        from local_rag.org.context import reset_active_org_id, set_active_org_id
        from local_rag.workspace.org import assert_scope_in_org

        token = set_active_org_id(org_id)
        try:
            assert_scope_in_org(req.scope_node_id, org_id)
            project_ids = collection_project_ids_for_scope(req.scope_node_id)
            if not project_ids:
                raise HTTPException(status_code=400, detail="No collections in scope for this node.")
            where = build_chroma_where(
                filter_source=req.filter_source,
                filter_doc_type=req.filter_doc_type,
                filter_team=req.filter_team,
                filter_doc_year=req.filter_doc_year,
                filter_corpus_type=req.filter_corpus_type,
                filter_business_unit=req.filter_business_unit,
                org_id=org_id,
                project_scope=project_ids,
                require_org_id=True,
            )
            outcome = execute_scoped_search(
                project_ids,
                query=req.query,
                max_results=req.max_results,
                where=where,
                scope_node_id=req.scope_node_id,
            )
            if outcome.status == "scope_not_found":
                raise HTTPException(status_code=404, detail=outcome.message)
            if outcome.status == "isolation_error":
                raise HTTPException(status_code=403, detail=outcome.message)
            from local_rag import vectorstore
            from local_rag.vectorstore import bm25_index_loaded

            chunk_count = vectorstore.status().chunk_count if vectorstore.is_ready() else 0
            bm25_stale = chunk_count > 0 and not bm25_index_loaded()
            from api.middleware.usage_metering import emit_usage_event

            emit_usage_event(
                org_id=org_id,
                event_type="search",
                metadata={"route": "workspace", "scope_node_id": req.scope_node_id},
            )
            return {
                "query": req.query,
                "scope_node_id": req.scope_node_id,
                "project_ids": outcome.project_ids,
                "status": outcome.status,
                "message": outcome.message,
                "total_found": len(outcome.hits),
                "metadata": {"bm25_stale": bm25_stale},
                "results": [
                    {
                        "document": hit.result.document,
                        "source": hit.result.source,
                        "score": hit.result.rerank_score,
                        "project_id": hit.project_id,
                    }
                    for hit in outcome.hits
                ],
            }
        except OrgIsolationError as exc:
            raise_from_exception(exc, status_code=403)
        except ValueError as exc:
            raise_from_exception(exc, status_code=400)
        finally:
            reset_active_org_id(token)


@router.get("/explorer", responses=RESPONSE_400)
async def workspace_document_explorer(
    org_id: Annotated[str, Depends(resolve_authorized_org_reader_id)],
    query: Annotated[ExplorerListQuery, Depends(explorer_list_query)],
) -> dict[str, Any]:
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.workspace.org import assert_scope_in_org

    token = set_active_org_id(org_id)
    try:
        assert_scope_in_org(query.scope_node_id, org_id)
        request = ExplorerListRequest(
            scope_node_id=query.scope_node_id,
            page=query.page,
            page_size=query.page_size,
            sort_by=query.sort_by,
            sort_order=query.sort_order,
            filters=query.filters,
        )
        return list_scope_documents(request)
    except OrgIsolationError as exc:
        raise_from_exception(exc, status_code=403)
    except OrgIsolationError as exc:
        raise_from_exception(exc, status_code=403)
    except ValueError as exc:
        raise_from_exception(exc, status_code=400)
    finally:
        reset_active_org_id(token)


@router.delete("/explorer/documents", responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_409))
async def workspace_delete_explorer_document(
    org_id: Annotated[str, Depends(resolve_authorized_org_member_id)],
    project_id: Annotated[str, Query(..., description="Collection project id")],
    source: Annotated[str, Query(..., description="Indexed source filename")],
    remove_upload: Annotated[bool, Query(description="Also delete staged upload file")] = False,
) -> dict[str, Any]:
    from api.ingest_dispatch import ingest_job_is_running
    from api.ingest_jobs import job_store
    from api.services.upload import assert_safe_filename
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.org.isolation import OrgIsolationError, assert_project_in_org

    safe_source = assert_safe_filename(source)
    token = set_active_org_id(org_id)
    try:
        assert_project_in_org(project_id, org_id)
        job, lock = job_store.namespace(project_id)
        if ingest_job_is_running(project_id, job, lock, org_id=org_id):
            raise HTTPException(
                status_code=409,
                detail="Ingestion is running for this collection — wait for it to finish first.",
            )
        try:
            payload = delete_scope_document(
                org_id=org_id,
                project_id=project_id,
                source=safe_source,
                remove_upload=remove_upload,
            )
        except ValueError as exc:
            raise_from_exception(exc, status_code=400)
        from local_rag.db.audit import audit_log

        audit_log(
            action="delete",
            org_id=org_id,
            resource_type="document",
            resource_id=safe_source,
            metadata={"project_id": project_id, "remove_upload": remove_upload},
        )
        return payload
    except OrgIsolationError as exc:
        log.warning("[security] Document delete isolation violation org_id=%s project_id=%s source=%s", org_id, project_id, safe_source)
        raise_from_exception(exc, status_code=403)
    finally:
        reset_active_org_id(token)


@router.get("/explorer/facets", responses=RESPONSE_400)
async def workspace_document_explorer_facets(
    org_id: Annotated[str, Depends(resolve_authorized_org_reader_id)],
    query: Annotated[ExplorerFacetsQuery, Depends(explorer_facets_query)],
) -> dict[str, Any]:
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.workspace.org import assert_scope_in_org

    token = set_active_org_id(org_id)
    try:
        assert_scope_in_org(query.scope_node_id, org_id)
        return list_scope_facets(
            scope_node_id=query.scope_node_id,
            filters=query.filters,
        )
    except ValueError as exc:
        raise_from_exception(exc, status_code=400)
    finally:
        reset_active_org_id(token)


@router.post("/generate/stream", responses=RESPONSE_400)
async def scoped_generate_stream(
    req: ScopedGenerateRequest,
    org_id: Annotated[str, Depends(resolve_authorized_org_reader_id)],
):
    """Stream generated answer for a structure scope using scoped retrieval."""
    from local_rag.index.chroma_filters import build_chroma_where
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.workspace.org import assert_scope_in_org

    try:
        assert_scope_in_org(req.scope_node_id, org_id)
    except OrgIsolationError as exc:
        raise_from_exception(exc, status_code=403)

    async def event_stream():
        org_token = set_active_org_id(org_id)
        try:
            assert_scope_in_org(req.scope_node_id, org_id)
            project_ids = collection_project_ids_for_scope(req.scope_node_id)
            where = build_chroma_where(
                filter_source=req.filter_source,
                filter_doc_type=req.filter_doc_type,
                filter_team=req.filter_team,
                filter_doc_year=req.filter_doc_year,
                filter_corpus_type=req.filter_corpus_type,
                filter_business_unit=req.filter_business_unit,
                org_id=org_id,
                project_scope=project_ids,
                require_org_id=True,
            )
            ctx = prepare_scoped_generate(
                scope_node_id=req.scope_node_id,
                query=req.question,
                max_results=req.max_results,
                where=where,
            )
            from local_rag.generation.status import RETRIEVAL_NO_LLM_STATUSES

            if ctx.search_outcome.status == "isolation_error":
                raise HTTPException(status_code=403, detail=ctx.search_outcome.message)
            if ctx.search_outcome.status in RETRIEVAL_NO_LLM_STATUSES:
                payload = _scoped_generate_payload(
                    req,
                    ctx,
                    "Information not found in knowledge base.",
                    generation_ms=0.0,
                )
                yield f"data: {json.dumps({'type': 'done', **payload})}\n\n"
                return
            if not ctx.search_outcome.project_ids:
                raise HTTPException(status_code=400, detail="No collections in scope for this node.")
            started = time.perf_counter()
            answer_parts: list[str] = []
            async for chunk_text in stream_scoped_answer(ctx, question=req.question):
                answer_parts.append(chunk_text)
                yield f"data: {json.dumps({'type': 'token', 'text': chunk_text})}\n\n"
            answer = finalize_scoped_answer(answer_parts, ctx)
            generation_ms = (time.perf_counter() - started) * 1000
            payload = _scoped_generate_payload(req, ctx, answer, generation_ms=generation_ms)
            yield f"data: {json.dumps({'type': 'done', **payload})}\n\n"
            from api.middleware.usage_metering import emit_usage_event

            emit_usage_event(
                org_id=org_id,
                event_type="generate",
                metadata={"route": "workspace_stream", "scope_node_id": req.scope_node_id},
            )
        except HTTPException as exc:
            log.warning("Scoped generate HTTP error scope=%s status=%d detail=%s", req.scope_node_id, exc.status_code, exc.detail)
            yield f"data: {json.dumps({'type': 'error', 'error': str(exc.detail)})}\n\n"
        except Exception as exc:
            log.exception("Scoped generate error scope=%s", req.scope_node_id)
            yield f"data: {json.dumps({'type': 'error', 'error': 'Generation failed. Check server logs.'})}\n\n"
        finally:
            reset_active_org_id(org_token)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
