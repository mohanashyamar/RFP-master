"""Trial login routes for visitors."""

from __future__ import annotations

from fastapi import APIRouter, Request

from api.openapi_responses import RESPONSE_404, RESPONSE_429, RESPONSE_503, merge_responses
from api.services.trial_login import start_trial_session, trial_status

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/trial")
def get_trial_status() -> dict[str, object]:
    return trial_status()


@router.post(
    "/trial",
    responses=merge_responses(RESPONSE_404, RESPONSE_429, RESPONSE_503),
)
def post_trial_login(request: Request) -> dict[str, object]:
    return start_trial_session(request)
