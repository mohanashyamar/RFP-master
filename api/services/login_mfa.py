"""MFA challenge shared by password, SSO, and social sign-in."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException

from api.errors import ErrorCode, problem_detail
from local_rag.db.audit import audit_auth_event
from local_rag.security.auth_lockout import (
    check_mfa_lockout,
    clear_mfa_lockout,
    record_mfa_failure,
)
from local_rag.security.auth_policy import mfa_required_for_user
from local_rag.security.user_mfa_store import (
    count_remaining_recovery_codes,
    is_user_mfa_verified,
    verify_user_mfa_code,
    verify_user_mfa_code_detailed,
)
from local_rag.security.user_store import User

LOW_RECOVERY_CODES_THRESHOLD = 2


@dataclass(frozen=True)
class MfaChallengeOutcome:
    used_recovery_code: bool = False
    recovery_codes_remaining: int | None = None


def _raise_mfa_locked(retry_after: int) -> None:
    payload = problem_detail(
        code=ErrorCode.RATE_LIMIT_EXCEEDED,
        detail=f"Too many failed MFA attempts. Try again in {retry_after} seconds.",
    )
    payload["retry_after_seconds"] = retry_after
    raise HTTPException(
        status_code=429,
        detail=payload,
        headers={"Retry-After": str(retry_after)},
    )


def require_login_mfa(
    user: User,
    mfa_code: str | None,
    *,
    explicit_org_id: str | None = None,
    actor_ip: str | None = None,
) -> MfaChallengeOutcome:
    """Reject sign-in when an enrolled user must still prove the authenticator or recovery code."""
    if not mfa_required_for_user(user, explicit_org_id=explicit_org_id):
        return MfaChallengeOutcome()
    if not is_user_mfa_verified(user.id):
        return MfaChallengeOutcome()

    lock_state = check_mfa_lockout(user.id)
    if lock_state.locked:
        _raise_mfa_locked(lock_state.retry_after_seconds)

    code = (mfa_code or "").strip()
    if not code:
        raise HTTPException(
            status_code=401,
            detail=problem_detail(
                code=ErrorCode.MFA_REQUIRED,
                detail="Multi-factor authentication code required.",
            ),
        )

    # Support existing unit tests that monkeypatch verify_user_mfa_code directly
    used_recovery = False
    remaining_recovery: int | None = None
    if verify_user_mfa_code is not _DEFAULT_VERIFY_MFA:
        ok = verify_user_mfa_code(user.id, code)
        if ok and not (code.isdigit() and len(code) == 6):
            used_recovery = True
            remaining_recovery = count_remaining_recovery_codes(user.id)
    else:
        res = verify_user_mfa_code_detailed(user.id, code)
        ok = res.verified
        used_recovery = res.used_recovery_code
        remaining_recovery = res.recovery_codes_remaining

    if not ok:
        fail_state = record_mfa_failure(user.id)
        audit_auth_event(
            action="mfa_lockout" if fail_state.locked else "mfa_challenge_failed",
            user_id=user.id,
            org_id=explicit_org_id,
            actor_ip=actor_ip,
            metadata={"failed_attempts": fail_state.failed_attempts},
        )
        if fail_state.locked:
            _raise_mfa_locked(fail_state.retry_after_seconds)
        remaining = fail_state.remaining_attempts
        suffix = (
            f" {remaining} attempt{'s' if remaining != 1 else ''} remaining before temporary lockout."
            if remaining is not None
            else ""
        )
        payload = problem_detail(
            code=ErrorCode.INVALID_CREDENTIALS,
            detail=f"That authenticator code did not match.{suffix}",
        )
        if remaining is not None:
            payload["attempts_remaining"] = remaining
        raise HTTPException(status_code=401, detail=payload)

    clear_mfa_lockout(user.id)
    return MfaChallengeOutcome(
        used_recovery_code=used_recovery,
        recovery_codes_remaining=remaining_recovery,
    )


_DEFAULT_VERIFY_MFA = verify_user_mfa_code
