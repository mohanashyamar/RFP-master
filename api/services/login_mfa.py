"""MFA challenge shared by password, SSO, and social sign-in."""

from __future__ import annotations

from fastapi import HTTPException

from api.errors import ErrorCode, problem_detail
from local_rag.security.auth_policy import mfa_required_for_user
from local_rag.security.user_mfa_store import is_user_mfa_verified, verify_user_mfa_code
from local_rag.security.user_store import User


def require_login_mfa(user: User, mfa_code: str | None, *, explicit_org_id: str | None = None) -> None:
    """Reject sign-in when an enrolled user must still prove the authenticator code."""
    if not mfa_required_for_user(user, explicit_org_id=explicit_org_id):
        return
    if not is_user_mfa_verified(user.id):
        return
    code = (mfa_code or "").strip()
    if not code:
        raise HTTPException(
            status_code=401,
            detail=problem_detail(
                code=ErrorCode.MFA_REQUIRED,
                detail="Multi-factor authentication code required.",
            ),
        )
    if not verify_user_mfa_code(user.id, code):
        raise HTTPException(
            status_code=401,
            detail=problem_detail(
                code=ErrorCode.INVALID_CREDENTIALS,
                detail="That authenticator code did not match. Try again.",
            ),
        )
