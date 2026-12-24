"""Public invitation preview and accept routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from api.openapi_responses import RESPONSE_400, RESPONSE_503, merge_responses
from api.services.org_invitation_service import InvitationRejected, accept_invitation, preview_invitation
from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.security.jwt_auth import is_jwt_configured

router = APIRouter(prefix="/api/auth", tags=["auth", "invitations"])


class InvitationTokenRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)


class AcceptInvitationRequest(InvitationTokenRequest):
    password: str | None = Field(default=None, min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=128)


def _ensure_identity_ready() -> None:
    if not is_postgres_store_enabled() or not is_jwt_configured():
        raise HTTPException(status_code=503, detail="Identity is not configured.")


@router.post(
    "/invitations/preview",
    responses=merge_responses(RESPONSE_400, RESPONSE_503),
)
def preview_invitation_api(body: InvitationTokenRequest) -> dict[str, Any]:
    _ensure_identity_ready()
    try:
        return preview_invitation(body.token)
    except InvitationRejected as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/invitations/accept",
    responses=merge_responses(RESPONSE_400, RESPONSE_503),
)
def accept_invitation_api(body: AcceptInvitationRequest) -> dict[str, Any]:
    _ensure_identity_ready()
    try:
        return accept_invitation(
            body.token,
            password=body.password,
            display_name=body.display_name,
        )
    except InvitationRejected as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
