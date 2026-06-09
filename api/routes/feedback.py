"""User feedback API routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api.models import FeedbackRequest, FeedbackResponse
from api.openapi_responses import RESPONSE_422
from local_rag.feedback.store import record_feedback
from local_rag.security.request_principal import get_request_principal

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


@router.post("", responses=RESPONSE_422)
def submit_feedback(req: FeedbackRequest) -> FeedbackResponse:
    if req.rating not in (-1, 1):
        raise HTTPException(status_code=422, detail="rating must be -1 or 1")
    actor = get_request_principal()
    stored = record_feedback(
        rating=req.rating,
        query=req.query,
        project_id=req.project_id,
        org_id=req.org_id,
        answer=req.answer,
        result_ids=req.result_ids,
        sources=req.sources,
        correction=req.correction,
        actor=actor.user_id if actor is not None else None,
    )
    return FeedbackResponse(stored=bool(stored.get("stored")), id=stored.get("query_sha256_16"))
