"""Regression tests for Auth, RBAC, and multi-tenant API security hardening."""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api.deps.org_role import (
    assert_caller_may_assign_org_role,
    assert_caller_may_modify_org_member,
    require_org_member,
    require_org_reader,
    resolve_effective_org_role,
)
from api.middleware.api_key import ApiKeyMiddleware, _exempt_paths
from api.routes import auth as auth_routes
from api.routes import openai_compat as oai_routes
from api.routes import org_invitations as org_inv_routes
from api.routes import organizations as org_routes
from api.routes import projects as projects_routes
from api.services.auth_cookies import is_secure_cookie_request, verify_cookie_csrf
from api.services.openai_compat import OpenAICompatError, _authenticate_jwt_token
from api.services.social_login import SocialLoginError, resolve_social_user
from local_rag.db.org_custom_roles_types import (
    OrgCustomRoleRow,
    PERM_INGEST_MANAGE,
    PERM_MEMBERS_MANAGE,
    PERM_SETTINGS_MANAGE,
)
from local_rag.security.api_key_cache import invalidate_api_key_cache
from local_rag.security.api_key_hash import hash_api_key_secret
from local_rag.security.api_key_registry import (
    authenticate_api_key_with_registry,
    bind_request_api_key_org_roles,
    bind_request_api_key_scope,
    load_scoped_api_key_registries,
)
from local_rag.security.auth_lockout import (
    MFA_MAX_ATTEMPTS,
    record_mfa_failure,
    record_password_failure,
    reset_in_memory_lockouts,
)
from local_rag.security.jwt_auth import AccessTokenClaims
from local_rag.security.org_roles import API_KEY_ROLE_READONLY
from local_rag.security.request_principal import (
    RequestPrincipal,
    bind_request_principal,
    reset_request_principal,
)
from local_rag.security.user_scope_cache import UserScopeSnapshot
from services.mcp_gateway.auth import McpAuthMiddleware

_REPO_ROOT = Path(__file__).resolve().parents[1]

def _make_app(router, *, with_middleware: bool = False) -> TestClient:
    app = FastAPI()
    if with_middleware:
        app.add_middleware(ApiKeyMiddleware)
    app.include_router(router)
    return TestClient(app)

# P1-1: Cross-tenant IDOR on GET /api/projects/archived

def test_p1_1_archived_projects_scoped_to_caller_org() -> None:
    client = _make_app(projects_routes.router)
    bind_request_api_key_scope(frozenset({"org-a"}))
    try:
        with (
            patch(
                "api.routes.projects.list_archived_projects",
                return_value=["proj-a1", "proj-b1"],
                autospec=True,
            ),
            patch(
                "local_rag.workspace.org.project_ids_for_org",
                side_effect=lambda oid: ["proj-a1"] if oid == "org-a" else ["proj-b1"],
            ),
        ):
            ok = client.get("/api/projects/archived", headers={"X-Org-Id": "org-a"})
            assert ok.status_code == 200
            assert ok.json()["archived"] == ["proj-a1"]

            cross = client.get("/api/projects/archived", headers={"X-Org-Id": "org-b"})
            assert cross.status_code == 403

            no_org = client.get("/api/projects/archived")
            assert no_org.status_code == 403
    finally:
        bind_request_api_key_scope(None)

# P1-2: Logout succeeds on expired access token (exempt from middleware)

def test_p1_2_logout_exempt_and_clears_cookie_with_expired_jwt() -> None:
    assert "/api/auth/logout" in _exempt_paths()
    client = _make_app(auth_routes.router, with_middleware=True)
    expired_claims = AccessTokenClaims(
        user_id="u-exp",
        jti="jti-exp",
        token_version=1,
        is_platform_admin=False,
        exp=1000,
    )
    with (
        patch.object(auth_routes, "_ensure_identity_ready", autospec=True),
        patch.object(auth_routes, "decode_access_token_allow_expired", return_value=expired_claims, autospec=True),
        patch.object(auth_routes, "deny_access_token_jti", autospec=True) as deny_jti,
        patch.object(auth_routes, "revoke_refresh_token", return_value=True, autospec=True) as revoke_rt,
        patch.object(auth_routes, "get_user_by_id", return_value=None, autospec=True),
    ):
        client.cookies.set("rag_studio_refresh_token", "refresh-token-value-123456")
        resp = client.post(
            "/api/auth/logout",
            headers={"Authorization": "Bearer expired.jwt.token"},
        )
    assert resp.status_code == 200
    assert resp.json()["status"] == "logged_out"
    deny_jti.assert_called_once_with("jti-exp", expires_at_unix=1000)
    revoke_rt.assert_called_once_with("refresh-token-value-123456")
    assert "Max-Age=0" in (resp.headers.get("set-cookie") or "")

# P1-3: Privilege escalation via custom members:manage role

def test_p1_3_custom_members_manage_cannot_escalate_or_modify_admin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mgr_role = OrgCustomRoleRow(
        id="r1",
        org_id="acme",
        role_key="hr_mgr",
        display_name="HR Manager",
        permissions=(PERM_MEMBERS_MANAGE,),
        created_at=None,
        updated_at=None,
    )
    super_custom = OrgCustomRoleRow(
        id="r2",
        org_id="acme",
        role_key="ops_lead",
        display_name="Ops Lead",
        permissions=(PERM_MEMBERS_MANAGE, PERM_SETTINGS_MANAGE),
        created_at=None,
        updated_at=None,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        must_change_password=False,        org_roles={"acme": "hr_mgr"},
    )
    principal = RequestPrincipal(user_id="u-hr", is_platform_admin=False, email="hr@acme.test", org_roles={"acme": "hr_mgr"})
    monkeypatch.setattr("api.deps.org_role.load_user_scope_snapshot", lambda uid: snapshot)
    monkeypatch.setattr(
        "local_rag.security.org_role_permissions.get_org_custom_role",
        lambda oid, rk: {"hr_mgr": mgr_role, "ops_lead": super_custom}.get(rk),
    )
    monkeypatch.setattr(
        "local_rag.db.org_custom_roles_store.get_org_custom_role",
        lambda oid, rk: {"hr_mgr": mgr_role, "ops_lead": super_custom}.get(rk),
    )

    tok = bind_request_principal(principal)
    bind_request_api_key_scope(frozenset({"acme"}))
    try:
        # Cannot assign org_admin
        with pytest.raises(HTTPException) as exc:
            assert_caller_may_assign_org_role("acme", "org_admin")
        assert exc.value.status_code == 403

        # Cannot assign custom role with extra permissions (settings:manage)
        with pytest.raises(HTTPException) as exc:
            assert_caller_may_assign_org_role("acme", "ops_lead")
        assert exc.value.status_code == 403

        # Can assign member
        assert_caller_may_assign_org_role("acme", "member")

        # Cannot modify or remove an existing org_admin
        with pytest.raises(HTTPException) as exc:
            assert_caller_may_modify_org_member("acme", target_user_id="u-admin", current_role="org_admin", desired_role=None)
        assert exc.value.status_code == 403

        # Cannot self-elevate / change own role
        with pytest.raises(HTTPException) as exc:
            assert_caller_may_modify_org_member("acme", target_user_id="u-hr", current_role="hr_mgr", desired_role="member")
        assert exc.value.status_code == 403

        # Bulk CSV invitation with org_admin row is also blocked
        client = _make_app(org_inv_routes.router)
        with (
            patch("api.routes.org_invitations.is_postgres_store_enabled", return_value=True),
            patch("api.services.org_invitation_service._require_org", return_value="acme"),
        ):
            res = client.post(
                "/api/organizations/acme/invitations/bulk",
                json={"csv": "alice@acme.test,org_admin\n", "default_role": "member"},
            )
        assert res.status_code == 403
    finally:
        reset_request_principal(tok)
        bind_request_api_key_scope(None)

# P1-4: /v1/ routes enforce must_change_password, password-age, and MFA gates

@pytest.mark.parametrize(
    ("must_change", "pw_expired", "mfa_req", "expected_code"),
    [
        (True, False, False, "must_change_password"),
        (False, True, False, "must_change_password"),
        (False, False, True, "mfa_enrollment_required"),
    ],
)
def test_p1_4_openai_compat_jwt_enforces_policy_gates(
    monkeypatch: pytest.MonkeyPatch,
    must_change: bool,
    pw_expired: bool,
    mfa_req: bool,
    expected_code: str,
) -> None:
    claims = AccessTokenClaims(user_id="u1", jti="j1", token_version=1, is_platform_admin=False, exp=9999999999)
    snap = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        must_change_password=must_change,        org_roles={"acme": "member"},
    )
    user = SimpleNamespace(id="u1", email="u1@acme.test", is_platform_admin=False)
    monkeypatch.setattr("api.services.openai_compat.is_jwt_configured", lambda: True)
    monkeypatch.setattr("api.services.openai_compat.decode_access_token", lambda tok: claims)
    monkeypatch.setattr("api.services.openai_compat.is_access_token_jti_denied", lambda jti: False)
    monkeypatch.setattr("api.services.openai_compat.load_user_scope_snapshot", lambda uid: snap)
    monkeypatch.setattr("api.services.openai_compat.get_user_by_id", lambda uid: user)
    monkeypatch.setattr("local_rag.security.auth_policy.password_change_required_for_age", lambda u: pw_expired)
    monkeypatch.setattr("local_rag.security.auth_policy.mfa_enrollment_required", lambda u: mfa_req)

    with pytest.raises(OpenAICompatError) as exc:
        _authenticate_jwt_token("valid.jwt.tok")
    assert exc.value.status_code == 403
    assert exc.value.code == expected_code

# P1-5: Custom org roles work in reader/member + deleted role returns 403 (not 500)

def test_p1_5_custom_org_role_allowed_and_deleted_role_returns_403(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    librarian = OrgCustomRoleRow(
        id="r-lib",
        org_id="acme",
        role_key="librarian",
        display_name="Librarian",
        permissions=(PERM_INGEST_MANAGE,),
        created_at=None,
        updated_at=None,
    )
    snap = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        must_change_password=False,        org_roles={"acme": "librarian"},
    )
    principal = RequestPrincipal(user_id="u-lib", is_platform_admin=False, email="lib@acme.test", org_roles={"acme": "librarian"})
    monkeypatch.setattr("api.deps.org_role.load_user_scope_snapshot", lambda uid: snap)

    tok = bind_request_principal(principal)
    bind_request_api_key_scope(frozenset({"acme"}))
    try:
        # Valid custom role passes reader & member
        monkeypatch.setattr("local_rag.security.org_role_permissions.get_org_custom_role", lambda oid, rk: librarian if rk == "librarian" else None)
        monkeypatch.setattr("local_rag.db.org_custom_roles_store.get_org_custom_role", lambda oid, rk: librarian if rk == "librarian" else None)
        assert resolve_effective_org_role("acme") == "librarian"
        require_org_reader("acme")
        require_org_member("acme")

        # Deleted custom role returns None -> 403 (never ValueError/500)
        monkeypatch.setattr("local_rag.security.org_role_permissions.get_org_custom_role", lambda oid, rk: None)
        monkeypatch.setattr("local_rag.db.org_custom_roles_store.get_org_custom_role", lambda oid, rk: None)
        assert resolve_effective_org_role("acme") is None
        with pytest.raises(HTTPException) as exc:
            require_org_reader("acme")
        assert exc.value.status_code == 403
    finally:
        reset_request_principal(tok)
        bind_request_api_key_scope(None)

# P1-6, P2-5, P2-6, Gap 1: Nginx CSP, Turnstile, OAuth form-action, rate-limit, HSTS

def test_nginx_csp_turnstile_oauth_rate_limit_and_hsts() -> None:
    text = (_REPO_ROOT / "docker" / "ui" / "nginx.conf.template").read_text(encoding="utf-8")
    assert "https://challenges.cloudflare.com" in text
    assert "frame-src 'self' https://challenges.cloudflare.com;" in text
    assert "https://login.microsoftonline.com" in text
    assert "https://appleid.apple.com" in text
    assert "proxy_set_header X-Forwarded-Host $host;" in text
    assert "limit_req_zone" in text
    assert "location /api/auth/" in text
    assert "limit_req zone=auth_limit" in text
    assert "limit_req zone=v1_limit" in text
    assert "Strict-Transport-Security" in text

# P2-1: Atomic lockout counter (no lost increments under concurrency)

def test_p2_1_atomic_lockout_increments_under_concurrency() -> None:
    reset_in_memory_lockouts()
    results: list[int] = []
    barrier = threading.Barrier(10)

    def _worker() -> None:
        barrier.wait()
        state = record_password_failure("race@example.test")
        results.append(state.failed_attempts)

    threads = [threading.Thread(target=_worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results) == list(range(1, 11))

    # MFA lockout atomic increments
    mfa_results = [record_mfa_failure("u-mfa-race") for _ in range(MFA_MAX_ATTEMPTS)]
    assert mfa_results[-1].locked is True
    assert mfa_results[-1].failed_attempts == MFA_MAX_ATTEMPTS

# P2-2: Postgres API key pass-the-hash blocked + atomic cache + fail-closed role

def test_p2_2_api_key_no_pass_the_hash_and_atomic_cache_and_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_secret = "sk-live-secret-123456"
    stored_hash = hash_api_key_secret(raw_secret)

    # Pass-the-hash MUST fail
    assert authenticate_api_key_with_registry(
        stored_hash,
        registry={stored_hash: frozenset({"acme"})},
        role_maps={stored_hash: {"acme": "member"}},
    ) is None

    # Real secret matches
    ok = authenticate_api_key_with_registry(
        raw_secret,
        registry={stored_hash: frozenset({"acme"})},
        role_maps={stored_hash: {"acme": "member"}},
    )
    assert ok is not None
    assert ok.org_roles == {"acme": "member"}

    # Missing role_map entry fails closed to readonly
    missing_role = authenticate_api_key_with_registry(
        raw_secret,
        registry={stored_hash: frozenset({"acme"})},
        role_maps={},
    )
    assert missing_role is not None
    assert missing_role.org_roles == {"acme": API_KEY_ROLE_READONLY}

    # Atomic cache calls loader only once across repeated calls
    invalidate_api_key_cache()
    calls = {"n": 0}

    def _loader():
        calls["n"] += 1
        return {stored_hash: frozenset({"acme"})}, {stored_hash: {"acme": "readonly"}}

    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("API_KEY_CACHE_TTL_SECONDS", "60")
    monkeypatch.setattr("local_rag.db.postgres.is_postgres_store_enabled", lambda: True)
    monkeypatch.setattr("local_rag.security.postgres_api_keys.load_postgres_api_key_registries", _loader)
    reg1, roles1 = load_scoped_api_key_registries()
    reg2, roles2 = load_scoped_api_key_registries()
    assert calls["n"] == 1
    assert reg1 == reg2
    assert roles1 == roles2
    invalidate_api_key_cache()

# P2-3: /api/auth/social/links NOT exempt from ApiKeyMiddleware policy gates

def test_p2_3_social_links_enforces_middleware_policy_gates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = FastAPI()
    app.add_middleware(ApiKeyMiddleware)

    @app.get("/api/auth/social/links")
    def _links():
        return {"ok": True}

    claims = AccessTokenClaims(user_id="u1", jti="j1", token_version=1, is_platform_admin=False, exp=9999999999)
    snap = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        must_change_password=True,        org_roles={"acme": "member"},
    )
    monkeypatch.setattr("api.middleware.api_key.is_jwt_configured", lambda: True)
    monkeypatch.setattr("api.middleware.api_key.decode_access_token", lambda tok: claims)
    monkeypatch.setattr("api.middleware.api_key.is_access_token_jti_denied", lambda jti: False)
    monkeypatch.setattr("api.middleware.api_key.load_user_scope_snapshot", lambda uid: snap)
    monkeypatch.setattr("api.middleware.api_key.get_user_by_id", lambda uid: SimpleNamespace(id="u1", email="u1@acme.test", is_platform_admin=False))

    client = TestClient(app)
    resp = client.get("/api/auth/social/links", headers={"Authorization": "Bearer valid.jwt"})
    assert resp.status_code == 403
    assert resp.json()["code"] == "must_change_password"

# P2-4: No silent cross-provider OAuth auto-linking on passwordless accounts

def test_p2_4_no_silent_cross_provider_auto_link_on_passwordless_account() -> None:
    existing = SimpleNamespace(id="u-pwless", email="a@example.test", is_active=True, is_platform_admin=False, password_login_enabled=False, password_hash=None)
    with (
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=existing, autospec=True),
        patch("api.services.social_login.get_user_org_grants", return_value=[], autospec=True),
        patch("api.services.social_login.link_social_identity", autospec=True) as link_fn,
    ):
        with pytest.raises(SocialLoginError) as caught:
            resolve_social_user(
                provider="github",
                subject="gh-99",
                email="a@example.test",
                email_verified=True,
                display_name="A",
            )
    assert caught.value.code == "account_exists"
    link_fn.assert_not_called()

# P2-5: Untrusted X-Forwarded-Host / X-Forwarded-Proto ignored in auth_cookies

def test_p2_5_untrusted_forwarded_headers_ignored_in_cookies_and_csrf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.1")

    # Untrusted peer spoofing X-Forwarded-Host to bypass CSRF -> blocked (403)
    untrusted_csrf = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.55"),
        headers={
            "origin": "https://evil.example",
            "host": "app.example.test",
            "x-forwarded-host": "evil.example",
        },
        url=SimpleNamespace(scheme="https", hostname="app.example.test"),
    )
    with pytest.raises(HTTPException) as exc:
        verify_cookie_csrf(untrusted_csrf)
    assert exc.value.status_code == 403

    # Untrusted peer spoofing X-Forwarded-Host: localhost to downgrade Secure cookie -> ignored (still True!)
    untrusted_secure = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.55"),
        headers={"host": "app.example.test", "x-forwarded-host": "localhost"},
        url=SimpleNamespace(scheme="http", hostname="app.example.test"),
    )
    assert is_secure_cookie_request(untrusted_secure) is True

    # Trusted proxy X-Forwarded-Host is honored
    trusted_csrf = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.1"),
        headers={
            "origin": "https://public.example.test",
            "host": "internal:8000",
            "x-forwarded-host": "public.example.test",
        },
        url=SimpleNamespace(scheme="http", hostname="internal"),
    )
    verify_cookie_csrf(trusted_csrf)

# P2-7: Regular org member cannot DELETE /api/projects/{project_id}

def test_p2_7_org_member_cannot_delete_project(monkeypatch: pytest.MonkeyPatch) -> None:
    snap = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        must_change_password=False,        org_roles={"acme": "member"},
    )
    principal = RequestPrincipal(user_id="u-mem", is_platform_admin=False, email="m@acme.test", org_roles={"acme": "member"})
    monkeypatch.setattr("api.deps.org_role.load_user_scope_snapshot", lambda uid: snap)
    monkeypatch.setattr("api.deps.org_scope.assert_org_id", lambda oid: oid)
    monkeypatch.setattr("api.deps.org_scope.assert_project_in_org", lambda pid, oid: None)

    client = _make_app(projects_routes.router)
    tok = bind_request_principal(principal)
    bind_request_api_key_scope(frozenset({"acme"}))
    try:
        resp = client.delete("/api/projects/demo-proj", headers={"X-Org-Id": "acme"})
        assert resp.status_code == 403
    finally:
        reset_request_principal(tok)
        bind_request_api_key_scope(None)

# Gap 2: /v1/ verifies org membership before applying rate limit

def test_gap2_v1_rejects_unverified_x_org_id_before_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api.services.openai_compat import CallerAuthContext

    caller = CallerAuthContext(
        org_scope=frozenset({"org-a"}),
        org_roles={"org-a": "member"},
        principal=None,
        rate_limit_identity="key:test",
    )
    rate_called = {"n": 0}

    async def _fake_rl(*args, **kwargs):
        rate_called["n"] += 1
        return None

    monkeypatch.setattr(oai_routes, "authenticate_openai_caller", lambda **kw: caller)
    monkeypatch.setattr(oai_routes, "_enforce_openai_rate_limit", _fake_rl)
    monkeypatch.setattr("api.services.openai_compat.load_workspace", lambda: SimpleNamespace())
    monkeypatch.setattr(
        "api.services.openai_compat.list_organizations",
        lambda ws: [SimpleNamespace(id="org-a"), SimpleNamespace(id="org-b")],
    )

    client = _make_app(oai_routes.router)
    resp = client.get("/v1/models", headers={"Authorization": "Bearer k", "X-Org-Id": "org-b"})
    assert resp.status_code == 403
    assert rate_called["n"] == 0

# Gap 3: MCP Gateway blocks expired password age

def test_gap3_mcp_gateway_blocks_expired_password_age(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FastAPI()
    app.add_middleware(McpAuthMiddleware)

    @app.get("/mcp")
    def _mcp():
        return {"ok": True}

    claims = AccessTokenClaims(user_id="u1", jti="j1", token_version=1, is_platform_admin=False, exp=9999999999)
    snap = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        must_change_password=False,        org_roles={"acme": "member"},
    )
    monkeypatch.setattr("services.mcp_gateway.auth.auth_registry_configured", lambda: True)
    monkeypatch.setattr("services.mcp_gateway.auth.resolve_bearer_claims", lambda h: claims)
    monkeypatch.setattr("services.mcp_gateway.auth.load_user_scope_for_claims", lambda c: snap)
    monkeypatch.setattr("local_rag.security.user_store.get_user_by_id", lambda uid: SimpleNamespace(id="u1"))
    monkeypatch.setattr("services.mcp_gateway.auth.password_change_required_for_age", lambda u: True)

    client = TestClient(app)
    resp = client.get("/mcp", headers={"Authorization": "Bearer valid.jwt"})
    assert resp.status_code == 403
    assert resp.json()["code"] == "must_change_password"

# Gap 4: /api/auth/refresh clears stale cookie on 401

def test_gap4_refresh_401_clears_stale_cookie() -> None:
    client = _make_app(auth_routes.router)
    with (
        patch.object(auth_routes, "_ensure_identity_ready", autospec=True),
        patch.object(auth_routes, "get_refresh_token_by_plaintext", return_value=None, autospec=True),
    ):
        client.cookies.set("rag_studio_refresh_token", "stale-expired-token-123456")
        resp = client.post("/api/auth/refresh")
    assert resp.status_code == 401
    set_cookie = resp.headers.get("set-cookie") or ""
    assert "rag_studio_refresh_token=" in set_cookie
    assert "Max-Age=0" in set_cookie

# Gap 5: Uniform 403 eliminates cross-tenant user UUID oracle in PUT /members

def test_gap5_put_members_uniform_403_no_uuid_oracle(monkeypatch: pytest.MonkeyPatch) -> None:
    snap = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        must_change_password=False,        org_roles={"acme": "org_admin"},
    )
    principal = RequestPrincipal(user_id="u-admin", is_platform_admin=False, email="admin@acme.test", org_roles={"acme": "org_admin"})
    other_org_user = SimpleNamespace(id="uuid-other-org", email="bob@other.test", display_name="Bob")

    monkeypatch.setattr("api.deps.org_role.load_user_scope_snapshot", lambda uid: snap)
    monkeypatch.setattr("local_rag.db.postgres.is_postgres_store_enabled", lambda: True)
    monkeypatch.setattr(org_routes, "load_workspace", lambda: SimpleNamespace(organization_by_id=lambda oid: SimpleNamespace(id=oid)))
    monkeypatch.setattr(
        "local_rag.security.user_store.list_org_members",
        lambda oid: [{"user_id": "u-admin", "role": "org_admin"}],
    )
    monkeypatch.setattr(
        "local_rag.security.user_store.get_user_by_id",
        lambda uid: other_org_user if uid == "uuid-other-org" else None,
    )
    monkeypatch.setattr("local_rag.db.org_invitation_store.has_accepted_invitation", lambda oid, email: False)

    client = _make_app(org_routes.router)
    tok = bind_request_principal(principal)
    bind_request_api_key_scope(frozenset({"acme"}))
    try:
        r_missing = client.put(
            "/api/organizations/acme/members",
            json={"members": [{"user_id": "uuid-does-not-exist", "role": "member"}]},
        )
        r_other = client.put(
            "/api/organizations/acme/members",
            json={"members": [{"user_id": "uuid-other-org", "role": "member"}]},
        )
    finally:
        reset_request_principal(tok)
        bind_request_api_key_scope(None)

    assert r_missing.status_code == 403
    assert r_other.status_code == 403
    assert r_missing.json() == r_other.json()
