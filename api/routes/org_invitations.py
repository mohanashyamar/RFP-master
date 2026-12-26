"""Org-admin invitation routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from api.deps.api_key_scope import assert_caller_may_access_org
from api.deps.org_role import assert_caller_may_assign_org_role, require_org_members_admin
from api.openapi_responses import RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_409, merge_responses
from api.services.org_invitation_service import (
    InvitationRejected,
    bulk_create_org_invitations,
    create_org_invitation,
    list_org_invitations,
    resend_org_invitation,
    revoke_org_invitation,
)
from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.security.request_principal import get_request_principal

router = APIRouter(prefix="/api/organizations", tags=["organizations", "invitations"])

_POSTGRES_REQUIRED = "Org member management requires PROJECT_STORE=postgres."


class CreateInvitationRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    role: str = Field(default="member", min_length=1, max_length=32)


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise HTTPException(status_code=501, detail=_POSTGRES_REQUIRED)


def _actor() -> str | None:
    principal = get_request_principal()
    return getattr(principal, "user_id", None) if principal else None


def _raise_invitation(exc: InvitationRejected) -> None:
    raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/{org_id}/invitations",
    responses=merge_responses(RESPONSE_403, RESPONSE_404),
)
async def list_invitations_api(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_members_admin(org_id)
    _require_postgres()
    try:
        return list_org_invitations(org_id)
    except InvitationRejected as exc:
        _raise_invitation(exc)
        raise


@router.post(
    "/{org_id}/invitations",
    status_code=201,
    responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_409),
)
async def create_invitation_api(org_id: str, req: CreateInvitationRequest) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_members_admin(org_id)
    assert_caller_may_assign_org_role(org_id, req.role)
    _require_postgres()
    try:
        return create_org_invitation(
            org_id,
            email=req.email,
            role=req.role,
            invited_by=_actor(),
        )
    except InvitationRejected as exc:
        _raise_invitation(exc)
        raise


@router.post(
    "/{org_id}/invitations/{invitation_id}/revoke",
    responses=merge_responses(RESPONSE_403, RESPONSE_404),
)
async def revoke_invitation_api(org_id: str, invitation_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_members_admin(org_id)
    _require_postgres()
    try:
        return revoke_org_invitation(org_id, invitation_id, actor=_actor())
    except InvitationRejected as exc:
        _raise_invitation(exc)
        raise


@router.post(
    "/{org_id}/invitations/{invitation_id}/resend",
    responses=merge_responses(RESPONSE_403, RESPONSE_404),
)
async def resend_invitation_api(org_id: str, invitation_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_members_admin(org_id)
    _require_postgres()
    try:
        return resend_org_invitation(org_id, invitation_id, actor=_actor())
    except InvitationRejected as exc:
        _raise_invitation(exc)
        raise


class BulkInvitationsRequest(BaseModel):
    csv: str = Field(..., min_length=3, max_length=100_000)
    default_role: str = Field(default="member", min_length=1, max_length=32)


@router.post(
    "/{org_id}/invitations/bulk",
    status_code=201,
    responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404),
)
async def bulk_create_invitations_api(org_id: str, req: BulkInvitationsRequest) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_members_admin(org_id)
    assert_caller_may_assign_org_role(org_id, req.default_role)
    _require_postgres()
    try:
        return bulk_create_org_invitations(
            org_id,
            csv_text=req.csv,
            invited_by=_actor(),
            default_role=req.default_role,
            role_guard=lambda target_role: assert_caller_may_assign_org_role(org_id, target_role),
        )
    except InvitationRejected as exc:
        _raise_invitation(exc)
        raise
