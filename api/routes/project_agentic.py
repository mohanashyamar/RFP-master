"""Dedicated project-scoped agentic multi-hop retrieval & synthesis route."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps.org_scope import require_project_reader_in_org
from api.middleware.usage_metering import schedule_usage_event
from api.openapi_responses import RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_503, merge_responses
from api.routes.generate import GenerateRequest
from api.services.project_generate import run_project_generate
from local_rag.logger import log
from local_rag.org.context import get_active_org_id
from local_rag.retrieval.agentic.schemas import AgenticTraceSchema

router = APIRouter(prefix="/api/projects", tags=["agentic"])


class AgenticQueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    max_results: int = Field(default=6, ge=1, le=20)
    max_steps: int = Field(default=3, ge=1, le=4)
    filter_source: str | None = None
    filter_doc_type: str | None = None
    filter_team: str | None = None
    filter_doc_year: str | None = None
    filter_corpus_type: str | None = None
    filter_business_unit: str | None = None
    filter_sheet_name: str | None = None
    filter_chunk_kind: str | None = None
    filter_group_label: str | None = None
    filter_absent_in: str | None = None
    filter_period: str | None = None
    filter_corpus_tags: dict[str, str] | None = None


class AgenticQueryResponse(BaseModel):
    question: str
    answer: str
    sources: list[str] = Field(default_factory=list)
    results: list[dict[str, Any]] = Field(default_factory=list)
    status: str
    message: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)
    faithfulness: dict[str, Any] | None = None
    agentic_trace: AgenticTraceSchema | None = None


@router.post(
    "/{project_id}/agentic/query",
    response_model=AgenticQueryResponse,
    operation_id="project_agentic_query",
    responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_503),
)
async def agentic_query_project(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
    req: AgenticQueryRequest,
) -> dict[str, Any]:
    """Run bounded multi-hop agentic retrieval with self-correction for a project."""
    gen_req = GenerateRequest(
        question=req.question,
        max_results=req.max_results,
        agentic=True,
        agentic_max_steps=req.max_steps,
        filter_source=req.filter_source,
        filter_doc_type=req.filter_doc_type,
        filter_team=req.filter_team,
        filter_doc_year=req.filter_doc_year,
        filter_corpus_type=req.filter_corpus_type,
        filter_business_unit=req.filter_business_unit,
        filter_sheet_name=req.filter_sheet_name,
        filter_chunk_kind=req.filter_chunk_kind,
        filter_group_label=req.filter_group_label,
        filter_absent_in=req.filter_absent_in,
        filter_period=req.filter_period,
        filter_corpus_tags=req.filter_corpus_tags,
    )
    try:
        payload = await run_project_generate(project_id, gen_req)
    except Exception as exc:
        log.warning("Project agentic query failed project_id=%s error=%s", project_id, exc)
        raise
    schedule_usage_event(
        org_id=get_active_org_id(),
        event_type="generate",
        metadata={"project_id": project_id, "route": "project_agentic", "max_steps": req.max_steps},
    )
    return payload
