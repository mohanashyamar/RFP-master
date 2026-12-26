"""User authentication routes (login, refresh, logout, register, profile)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from api.deps.admin import require_admin
from api.deps.auth import AuthenticatedUser, require_authenticated_user
from local_rag.logger import log
from api.errors import ErrorCode, problem_detail
from api.services.auth_cookies import clear_refresh_token_cookie, raise_refresh_unauthorized, resolve_refresh_token, set_refresh_token_cookie
from local_rag.security.messages import INVALID_CREDENTIALS_DETAIL
from api.middleware.auth_rate_limit import login_rate_limit_status
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.security_events import log_auth_login_failure
from api.openapi_responses import (
    RESPONSE_400,
    RESPONSE_401,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_429,
    RESPONSE_503,
    merge_responses,
)
from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.security.jwt_auth import (
    access_expire_minutes,
    create_access_token,
    decode_access_token,
    decode_access_token_allow_expired,
    is_jwt_configured,
    resolve_bearer_token,
)
from local_rag.security.jwt_denylist import deny_access_token_jti
from local_rag.security.bootstrap_credentials import resolve_portal_login_email
from local_rag.security.password import verify_password_or_dummy
from local_rag.security.org_roles import USER_ORG_ROLE_MEMBER, normalize_user_org_role
from local_rag.security.user_store import (
    OrgGrant,
    User,
    change_user_password,
    create_user,
    get_refresh_token_by_plaintext,
    get_user_by_email,
    get_user_by_id,
    get_user_org_grants,
    issue_refresh_token,
    revoke_refresh_token,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

_LOGIN_RESPONSES = merge_responses(RESPONSE_503, RESPONSE_429, RESPONSE_401, RESPONSE_403)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1)
    mfa_code: str | None = Field(default=None, min_length=6, max_length=32)


class PortalLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1)
    mfa_code: str | None = Field(default=None, min_length=6, max_length=32)


class OrgLoginRequest(PortalLoginRequest):
    org_id: str = Field(..., min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(default="", max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8)
    display_name: str | None = Field(default=None, max_length=128)
    is_platform_admin: bool = False
    org_grants: list[str] = Field(default_factory=list)


class RefreshRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=16)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=16)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    must_change_password: bool = False
    mfa_enrollment_required: bool = False
    recovery_codes_remaining: int | None = None


class MfaSetupResponse(BaseModel):
    secret: str
    provisioning_uri: str


class MfaStatusResponse(BaseModel):
    enrolled: bool
    verified: bool
    enrollment_required: bool
    recovery_codes: list[str] | None = None


class AdminMfaResetRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=128)


class MfaConfirmRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=8)


class RegisterResponse(BaseModel):
    user_id: str
    email: str


class OrgGrantResponse(BaseModel):
    org_id: str
    role: str
    permissions: list[str] = Field(default_factory=list)
    can_manage_structure: bool = False
    can_manage_members: bool = False
    can_manage_settings: bool = False
    can_manage_ingest: bool = False


class MeResponse(BaseModel):
    user_id: str
    email: str
    display_name: str | None
    is_platform_admin: bool
    org_grants: list[str]
    org_memberships: list[OrgGrantResponse] = Field(default_factory=list)
    must_change_password: bool = False
    mfa_enrolled: bool = False
    mfa_enrollment_required: bool = False
    is_trial: bool = False
    email_verified: bool = True
    password_login_enabled: bool = True
    has_password: bool = True
    recovery_codes_remaining: int | None = None


def _ensure_identity_ready() -> None:
    if not is_postgres_store_enabled():
        log.error("[security] Auth unavailable: PROJECT_STORE=postgres and DATABASE_URL required")
        raise HTTPException(
            status_code=503,
            detail="User authentication requires PROJECT_STORE=postgres and DATABASE_URL.",
        )
    if not is_jwt_configured():
        log.error("[security] Auth unavailable: JWT_SECRET_KEY not configured")
        raise HTTPException(
            status_code=503,
            detail="JWT_SECRET_KEY must be set (minimum 32 characters).",
        )


def _client_ip(request: Request) -> str:
    from api.deps.client_ip import resolve_client_ip

    return resolve_client_ip(request)


def _login_audit_org_id(user: User, explicit_org_id: str | None = None) -> str:
    from local_rag.db.audit import platform_org_id

    if explicit_org_id:
        return explicit_org_id
    if user.is_platform_admin:
        return platform_org_id()
    grants = get_user_org_grants(user.id)
    return grants[0].org_id if grants else platform_org_id()


def _issue_token_pair(
    user: User,
    *,
    explicit_org_id: str | None = None,
    refresh_expires_at: datetime | None = None,
    request: Request | None = None,
    response: Response | None = None,
) -> TokenResponse:
    from local_rag.security.auth_policy import (
        mfa_enrollment_required,
        password_change_required_for_age,
        resolve_access_expire_minutes,
        resolve_session_timeout_minutes,
    )

    access_mins = resolve_access_expire_minutes(user, explicit_org_id=explicit_org_id)
    session_mins = resolve_session_timeout_minutes(user, explicit_org_id=explicit_org_id)
    from local_rag.security.trial_access import is_trial_user, trial_session_minutes

    trial_deadline = refresh_expires_at
    if is_trial_user(user):
        session_mins = trial_session_minutes()
        access_mins = min(access_mins, session_mins)
        if trial_deadline is not None:
            from local_rag.security.trial_access import trial_minutes_remaining

            remaining = trial_minutes_remaining(trial_deadline)
            if remaining < 1:
                raise HTTPException(
                    status_code=401,
                    detail="This trial session has ended. Start the demo again from the sign-in page.",
                )
            session_mins = remaining
            access_mins = min(access_mins, remaining)
    access_token, _jti = create_access_token(
        user.id,
        token_version=user.token_version,
        is_platform_admin=user.is_platform_admin,
        expire_minutes=access_mins,
    )
    from api.services.auth_security_alerts import notify_if_new_device_login

    notify_if_new_device_login(user, request=request)
    refresh_token, record = issue_refresh_token(
        user.id,
        expire_minutes=session_mins,
        expires_at=trial_deadline if is_trial_user(user) else None,
    )
    if request is not None and getattr(record, "id", None):
        from local_rag.security.session_store import record_refresh_token_metadata

        record_refresh_token_metadata(
            record.id,
            user_agent=request.headers.get("user-agent"),
            ip_address=_client_ip(request),
        )
    must_change = user.must_change_password or password_change_required_for_age(
        user,
        explicit_org_id=explicit_org_id,
    )
    if response is not None:
        set_refresh_token_cookie(response, refresh_token, request=request, max_age=session_mins * 60)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=access_mins * 60,
        must_change_password=must_change,
        mfa_enrollment_required=mfa_enrollment_required(user, explicit_org_id=explicit_org_id),
    )


def _finalize_password_login(
    user: User,
    *,
    explicit_org_id: str | None = None,
    mfa_code: str | None = None,
    plain_password: str | None = None,
    request: Request | None = None,
    response: Response | None = None,
) -> TokenResponse:
    from api.services.login_mfa import require_login_mfa
    from local_rag.security.auth_policy import password_below_policy_minimum

    actor_ip = _client_ip(request) if request is not None else None
    mfa_outcome = require_login_mfa(
        user, mfa_code, explicit_org_id=explicit_org_id, actor_ip=actor_ip
    )
    pair = _issue_token_pair(user, explicit_org_id=explicit_org_id, request=request, response=response)
    updates: dict[str, object] = {}
    if mfa_outcome and mfa_outcome.used_recovery_code:
        updates["recovery_codes_remaining"] = mfa_outcome.recovery_codes_remaining
    if plain_password and not pair.must_change_password:
        if password_below_policy_minimum(plain_password, user, explicit_org_id=explicit_org_id):
            updates["must_change_password"] = True
    return pair.model_copy(update=updates) if updates else pair


def _reject_force_sso_password_login(user: User) -> None:
    if user.is_platform_admin:
        return
    from local_rag.security.sso_policy import password_login_blocked_for_org

    for grant in get_user_org_grants(user.id):
        if password_login_blocked_for_org(grant.org_id):
            raise HTTPException(
                status_code=403,
                detail=problem_detail(
                    code=ErrorCode.INVALID_CREDENTIALS,
                    detail="Password login is disabled. Use SSO for this organization.",
                ),
            )


def _invalid_credentials_response() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail=problem_detail(
            code=ErrorCode.INVALID_CREDENTIALS,
            detail=INVALID_CREDENTIALS_DETAIL,
        ),
    )


def _raise_login_locked(retry_after: int, detail_msg: str) -> None:
    payload = problem_detail(
        code=ErrorCode.RATE_LIMIT_EXCEEDED,
        detail=detail_msg,
    )
    payload["retry_after_seconds"] = retry_after
    raise HTTPException(
        status_code=429,
        detail=payload,
        headers={"Retry-After": str(retry_after)},
    )


def _authenticate_password_login(
    request: Request,
    *,
    email: str,
    password: str,
) -> User:
    from local_rag.db.audit import audit_auth_event
    from local_rag.security.auth_lockout import (
        check_password_lockout,
        clear_password_lockout,
        record_password_failure,
    )

    client_ip = _client_ip(request)
    lock_state = check_password_lockout(email)
    if lock_state.locked:
        log_auth_login_failure(email=email, reason="account_locked", client_ip=client_ip)
        _raise_login_locked(
            lock_state.retry_after_seconds,
            f"Too many failed login attempts. Try again in {lock_state.retry_after_seconds} seconds.",
        )
    limit_status = login_rate_limit_status(client_ip=client_ip, email=email)
    if limit_status == LoginRateLimitStatus.UNAVAILABLE:
        raise HTTPException(
            status_code=503,
            detail=problem_detail(
                code=ErrorCode.SERVICE_UNAVAILABLE,
                detail="Login is temporarily unavailable. Try again later.",
            ),
        )
    if limit_status == LoginRateLimitStatus.LIMITED:
        log_auth_login_failure(email=email, reason="rate_limited", client_ip=client_ip)
        audit_auth_event(action="login_rate_limited", actor_ip=client_ip)
        _raise_login_locked(60, "Too many login attempts. Try again in 60 seconds.")
    user = get_user_by_email(email)
    password_hash = None
    if user is not None and getattr(user, "password_login_enabled", True) and user.password_hash:
        password_hash = user.password_hash
    if not verify_password_or_dummy(password, password_hash):
        fail_state = record_password_failure(email)
        log_auth_login_failure(email=email, reason="invalid_password", client_ip=client_ip)
        if fail_state.locked:
            audit_auth_event(
                action="login_lockout",
                user_id=user.id if user is not None else None,
                actor_ip=client_ip,
                metadata={"failed_attempts": fail_state.failed_attempts},
            )
            _raise_login_locked(
                fail_state.retry_after_seconds,
                f"Too many failed login attempts. Try again in {fail_state.retry_after_seconds} seconds.",
            )
        raise _invalid_credentials_response()
    if user is None:
        log_auth_login_failure(email=email, reason="inactive", client_ip=client_ip)
        raise _invalid_credentials_response()
    if not user.is_active:
        log_auth_login_failure(email=email, reason="inactive", client_ip=client_ip)
        raise HTTPException(
            status_code=401,
            detail=problem_detail(
                code=ErrorCode.INVALID_CREDENTIALS,
                detail="This account has been deactivated. Contact your administrator.",
            ),
        )
    clear_password_lockout(email)
    return user


def _refresh_token_valid(record: object) -> bool:
    revoked_at = getattr(record, "revoked_at", None)
    expires_at = getattr(record, "expires_at", None)
    if revoked_at is not None or expires_at is None:
        return False
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at > datetime.now(UTC)


@router.post("/login", responses=_LOGIN_RESPONSES)
def login(request: Request, response: Response, body: LoginRequest) -> TokenResponse:
    _ensure_identity_ready()
    user = _authenticate_password_login(
        request,
        email=str(body.email),
        password=body.password,
    )
    _reject_force_sso_password_login(user)
    from local_rag.db.audit import audit_login

    audit_login(
        user_id=user.id,
        org_id=_login_audit_org_id(user),
        actor_ip=_client_ip(request),
    )
    log.info("Login success user_id=%s ip=%s", user.id, _client_ip(request))
    return _finalize_password_login(user, mfa_code=body.mfa_code, plain_password=body.password, request=request, response=response)


@router.post("/login/vendor", responses=_LOGIN_RESPONSES)
def login_vendor(request: Request, response: Response, body: PortalLoginRequest) -> TokenResponse:
    _ensure_identity_ready()
    try:
        email = resolve_portal_login_email(portal="vendor", username=body.username)
    except ValueError as exc:
        log.warning("[security] Vendor portal login failed: unknown username ip=%s reason=%s", _client_ip(request), exc)
        raise _invalid_credentials_response() from exc
    user = _authenticate_password_login(request, email=email, password=body.password)
    if not user.is_platform_admin:
        log.warning("Vendor login rejected: not platform admin user_id=%s ip=%s", user.id, _client_ip(request))
        raise _invalid_credentials_response()
    from local_rag.db.audit import audit_login

    audit_login(
        user_id=user.id,
        org_id=_login_audit_org_id(user),
        actor_ip=_client_ip(request),
    )
    log.info("Vendor login success user_id=%s ip=%s", user.id, _client_ip(request))
    return _finalize_password_login(user, mfa_code=body.mfa_code, request=request, response=response)


@router.post("/login/org", responses=_LOGIN_RESPONSES)
def login_org(request: Request, response: Response, body: OrgLoginRequest) -> TokenResponse:
    _ensure_identity_ready()
    org_id = str(body.org_id).strip().lower()
    if not org_id:
        raise _invalid_credentials_response()
    from local_rag.security.sso_policy import password_login_blocked_for_org

    if password_login_blocked_for_org(org_id):
        raise HTTPException(
            status_code=403,
            detail=problem_detail(
                code=ErrorCode.INVALID_CREDENTIALS,
                detail="Password login is disabled. Use SSO for this organization.",
            ),
        )
    try:
        email = resolve_portal_login_email(portal="org", username=body.username, org_id=org_id)
    except ValueError as exc:
        log.warning("[security] Org portal login failed: unknown username org=%s ip=%s reason=%s", org_id, _client_ip(request), exc)
        raise _invalid_credentials_response() from exc
    user = _authenticate_password_login(request, email=email, password=body.password)
    if user.is_platform_admin:
        log.warning("Org login rejected: platform admin cannot use org portal user_id=%s org=%s ip=%s", user.id, org_id, _client_ip(request))
        raise _invalid_credentials_response()
    grants = get_user_org_grants(user.id)
    if not any(grant.org_id == org_id for grant in grants):
        log.warning("Org login rejected: no grant user_id=%s org=%s ip=%s", user.id, org_id, _client_ip(request))
        raise _invalid_credentials_response()
    from local_rag.db.audit import audit_login

    audit_login(
        user_id=user.id,
        org_id=_login_audit_org_id(user, explicit_org_id=org_id),
        actor_ip=_client_ip(request),
    )
    log.info("Org login success user_id=%s org=%s ip=%s", user.id, org_id, _client_ip(request))
    return _finalize_password_login(user, explicit_org_id=org_id, mfa_code=body.mfa_code, plain_password=body.password, request=request, response=response)


@router.post(
    "/change-password",
    responses=merge_responses(RESPONSE_503, RESPONSE_401, RESPONSE_403, RESPONSE_400),
)
def change_password(
    request: Request,
    response: Response,
    body: ChangePasswordRequest,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> TokenResponse:
    from local_rag.db.audit import audit_auth_event

    _ensure_identity_ready()
    user = get_user_by_id(current.user_id)
    if user is None or not user.is_active:
        log.warning("[security] Password change rejected: account inactive user_id=%s", current.user_id)
        raise HTTPException(status_code=403, detail="Account is inactive.")
    _reject_force_sso_password_login(user)
    has_existing_password = bool(getattr(user, "password_login_enabled", True) and user.password_hash)
    if has_existing_password:
        if not body.current_password or not verify_password_or_dummy(body.current_password, user.password_hash):
            log.warning("Password change rejected: wrong current password user_id=%s", current.user_id)
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
        if verify_password_or_dummy(body.new_password, user.password_hash):
            raise HTTPException(status_code=400, detail="New password must differ from the current password.")
    try:
        updated = change_user_password(
            user.id,
            body.new_password,
            enable_password_login=not has_existing_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit_auth_event(
        action="password_set" if not has_existing_password else "password_change",
        user_id=user.id,
        org_id=_login_audit_org_id(user),
        actor_ip=_client_ip(request),
    )
    from api.services.auth_security_alerts import send_password_changed_alert_email

    send_password_changed_alert_email(to_email=updated.email, display_name=updated.display_name, reason="set" if not has_existing_password else "changed", ip_address=_client_ip(request))
    log.info("Password changed user_id=%s", user.id)
    return _issue_token_pair(updated, request=request, response=response)


@router.post(
    "/refresh",
    responses=merge_responses(RESPONSE_503, RESPONSE_401, RESPONSE_403),
)
def refresh_tokens(request: Request, response: Response, body: RefreshRequest | None = None) -> TokenResponse:
    _ensure_identity_ready()
    try:
        raw_refresh_token = resolve_refresh_token(request, body.refresh_token if body else None, required=True)
    except HTTPException as exc:
        if exc.status_code == 401:
            raise_refresh_unauthorized(request, str(exc.detail))
        raise
    record = get_refresh_token_by_plaintext(raw_refresh_token)
    if record is None:
        log.warning("Refresh rejected: unknown token")
        raise_refresh_unauthorized(request)
    if getattr(record, "revoked_at", None) is not None:
        from local_rag.security.user_store import bump_token_version, revoke_all_refresh_tokens_for_user

        log.warning("[security] Refresh token reuse detected; revoking all sessions user_id=%s", record.user_id)
        revoke_all_refresh_tokens_for_user(record.user_id)
        bump_token_version(record.user_id)
        raise_refresh_unauthorized(request)
    if not _refresh_token_valid(record):
        log.warning("Refresh rejected: expired token")
        raise_refresh_unauthorized(request)
    user = get_user_by_id(record.user_id)
    if user is None or not user.is_active:
        log.warning("Refresh rejected: account inactive user_id=%s", record.user_id)
        raise HTTPException(status_code=403, detail="Account is inactive.")
    if not revoke_refresh_token(raw_refresh_token):
        from local_rag.security.user_store import bump_token_version, revoke_all_refresh_tokens_for_user

        log.warning("[security] Concurrent refresh token replay detected; revoking all sessions user_id=%s", record.user_id)
        revoke_all_refresh_tokens_for_user(record.user_id)
        bump_token_version(record.user_id)
        raise_refresh_unauthorized(request)
    log.debug("Tokens refreshed user_id=%s", user.id)
    from local_rag.security.trial_access import is_trial_user

    trial_deadline = record.expires_at if is_trial_user(user) else None
    return _issue_token_pair(user, refresh_expires_at=trial_deadline, request=request, response=response)


@router.post("/logout", responses=RESPONSE_503)
def logout(
    request: Request,
    response: Response,
    body: LogoutRequest | None = None,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> dict[str, str]:
    _ensure_identity_ready()
    raw_refresh_token = resolve_refresh_token(request, body.refresh_token if body else None)
    if raw_refresh_token:
        revoke_refresh_token(raw_refresh_token)
    clear_refresh_token_cookie(response, request=request)
    access_token = resolve_bearer_token(authorization)
    logout_user_id: str | None = None
    logout_org_id: str | None = None
    if access_token:
        claims = decode_access_token_allow_expired(access_token)
        if claims is not None:
            deny_access_token_jti(claims.jti, expires_at_unix=claims.exp)
            logout_user_id = claims.user_id
            user = get_user_by_id(logout_user_id)
            if user is not None:
                logout_org_id = _login_audit_org_id(user)
    if logout_user_id and logout_org_id:
        from local_rag.db.audit import audit_logout

        audit_logout(
            user_id=logout_user_id,
            org_id=logout_org_id,
            actor_ip=_client_ip(request),
        )
    log.info("Logout user_id=%s ip=%s", logout_user_id or "anonymous", _client_ip(request))
    return {"status": "logged_out"}


@router.post("/register", status_code=201, responses=merge_responses(RESPONSE_503, RESPONSE_409))
def register_user(
    body: RegisterRequest,
    _: Annotated[None, Depends(require_admin)],
) -> RegisterResponse:
    _ensure_identity_ready()
    if get_user_by_email(str(body.email)) is not None:
        log.warning("Register rejected: email already exists email=%.3s***", body.email)
        raise HTTPException(status_code=409, detail="Email is already registered.")
    try:
        user = create_user(
            str(body.email),
            body.password,
            display_name=body.display_name,
            is_platform_admin=body.is_platform_admin,
            org_ids=[
                OrgGrant(org_id=org_id, role=USER_ORG_ROLE_MEMBER)
                for org_id in body.org_grants
            ],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    log.info("User registered user_id=%s is_admin=%s org_grants=%s", user.id, body.is_platform_admin, body.org_grants)
    return RegisterResponse(user_id=user.id, email=user.email)


@router.get("/me", responses=merge_responses(RESPONSE_503, RESPONSE_401))
def get_me(current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)]) -> MeResponse:
    _ensure_identity_ready()
    from local_rag.security.auth_policy import mfa_enrollment_required, password_change_required_for_age
    from local_rag.security.user_mfa_store import is_user_mfa_verified

    grants = get_user_org_grants(current.user_id)
    user = get_user_by_id(current.user_id)
    must_change = current.must_change_password
    mfa_enroll_required = False
    if user is not None:
        must_change = must_change or password_change_required_for_age(user)
        mfa_enroll_required = mfa_enrollment_required(user)
    from api.services.org_custom_roles_service import get_org_access

    from local_rag.security.trial_access import is_trial_user

    trial_user = is_trial_user(user)
    memberships: list[OrgGrantResponse] = []
    for grant in grants:
        access = get_org_access(grant.org_id, grant.role)
        memberships.append(
            OrgGrantResponse(
                org_id=grant.org_id,
                role=grant.role,
                permissions=[] if trial_user else list(access["permissions"]),
                can_manage_structure=False if trial_user else bool(access["can_manage_structure"]),
                can_manage_members=False if trial_user else bool(access["can_manage_members"]),
                can_manage_settings=False if trial_user else bool(access["can_manage_settings"]),
                can_manage_ingest=False if trial_user else bool(access["can_manage_ingest"]),
            )
        )
    return MeResponse(
        user_id=current.user_id,
        email=current.email,
        display_name=current.display_name,
        is_platform_admin=current.is_platform_admin,
        org_grants=[grant.org_id for grant in grants],
        org_memberships=memberships,
        must_change_password=must_change,
        mfa_enrolled=(mfa_enrolled := is_user_mfa_verified(current.user_id)),
        mfa_enrollment_required=mfa_enroll_required,
        is_trial=trial_user,
        email_verified=bool(getattr(user, "email_verified", True)) if user is not None else True,
        password_login_enabled=(has_pw := bool(getattr(user, "password_login_enabled", True) and user.password_hash) if user is not None else True),
        has_password=has_pw,
        recovery_codes_remaining=__import__("local_rag.security.user_mfa_store", fromlist=["count_remaining_recovery_codes"]).count_remaining_recovery_codes(current.user_id) if mfa_enrolled else None,
    )
