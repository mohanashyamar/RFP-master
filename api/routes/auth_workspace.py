"""Authenticated self-service workspace creation for users without an org grant."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from api.deps.auth import AuthenticatedUser, require_authenticated_user
from api.routes.auth import _ensure_identity_ready, _issue_token_pair
from api.services.personal_workspace_service import is_self_signup_enabled, provision_workspace
from local_rag.logger import log
from local_rag.security.user_store import get_user_by_id, get_user_org_grants

router = APIRouter(prefix="/api/auth/workspaces", tags=["auth", "workspaces"])


class CreateWorkspaceRequest(BaseModel):
    workspace_type: Literal["personal", "team"] = "personal"
    workspace_name: str | None = Field(default=None, max_length=80)
    company_name: str | None = Field(default=None, max_length=80)


@router.post("/create")
def create_first_workspace(
    request: Request,
    response: Response,
    body: CreateWorkspaceRequest,
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, Any]:
    """Create a first workspace for an authenticated user who has no organization grants yet."""
    _ensure_identity_ready()
    if not is_self_signup_enabled():
        raise HTTPException(
            status_code=403,
            detail="Self-service workspace creation is disabled on this server.",
        )

    user = get_user_by_id(auth.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")

    existing_grants = get_user_org_grants(user.id)
    if existing_grants:
        raise HTTPException(
            status_code=400,
            detail="Your account already belongs to a workspace.",
        )

    company_name = (body.company_name or "").strip() or None
    workspace_name = (body.workspace_name or "").strip() or None
    if body.workspace_type == "team" and not (company_name or workspace_name):
        raise HTTPException(status_code=400, detail="Enter your company or team workspace name.")

    try:
        org_id, provisioned_name = provision_workspace(
            user_id=user.id,
            email=user.email,
            display_name=user.display_name,
            workspace_name=workspace_name,
            workspace_type=body.workspace_type,
            company_name=company_name,
        )
    except Exception as exc:
        log.error("[auth_workspace] Workspace creation failed user_id=%s err=%s", user.id, exc)
        raise HTTPException(status_code=500, detail="Could not create your workspace. Try again.") from exc

    tokens = _issue_token_pair(user, explicit_org_id=org_id, request=request, response=response)
    return {
        "status": "authenticated",
        **tokens.model_dump(),
        "org_id": org_id,
        "workspace_name": provisioned_name,
    }
