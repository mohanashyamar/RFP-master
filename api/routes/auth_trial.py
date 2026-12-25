"""Trial login routes for visitors."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from api.services.auth_cookies import set_refresh_token_cookie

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
def post_trial_login(request: Request, response: Response) -> dict[str, object]:
    payload = start_trial_session(request)
    rt = payload.get("refresh_token") if isinstance(payload, dict) else None
    if isinstance(rt, str) and rt:
        set_refresh_token_cookie(response, rt, request=request)
    return payload
