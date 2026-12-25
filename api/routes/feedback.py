"""User feedback API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from api.deps.api_key_scope import assert_caller_may_access_org
from api.deps.org_role import require_api_authenticated, require_org_reader

from api.models import FeedbackRequest, FeedbackResponse
from api.openapi_responses import RESPONSE_422
from api.safe_errors import ACCESS_DENIED_DETAIL
from local_rag.feedback.store import record_feedback
from local_rag.org.context import get_active_org_id
from local_rag.org.storage import resolve_project_org_context
from local_rag.security.request_principal import get_request_principal

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


def _resolve_feedback_org_id(req: FeedbackRequest) -> str | None:
    org_id: str | None = None
    if req.project_id:
        org_id, _node_id = resolve_project_org_context(req.project_id)
    if not org_id:
        org_id = get_active_org_id()
    body_org = (req.org_id or "").strip() or None
    if body_org and org_id and body_org != org_id:
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL)
    return org_id or body_org


@router.post("", responses=RESPONSE_422)
def submit_feedback(
    req: FeedbackRequest,
    _: Annotated[None, Depends(require_api_authenticated)],
) -> FeedbackResponse:
    if req.rating not in (-1, 1):
        raise HTTPException(status_code=422, detail="rating must be -1 or 1")
    actor = get_request_principal()
    org_id = _resolve_feedback_org_id(req)
    if org_id:
        require_org_reader(org_id)
        assert_caller_may_access_org(org_id)
    stored = record_feedback(
        rating=req.rating,
        query=req.query,
        project_id=req.project_id,
        org_id=org_id,
        answer=req.answer,
        result_ids=req.result_ids,
        sources=req.sources,
        correction=req.correction,
        actor=actor.user_id if actor is not None else None,
    )
    return FeedbackResponse(stored=bool(stored.get("stored")), id=stored.get("query_sha256_16"))
