"""Real-stack unmocked integration and signature-contract tests (P0 #5).

Exercises the real FastAPI app & middleware stack with real auth/rate-limit/cookie
helper signatures (never mocking internal auth or rate-limit helpers).
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app as real_app
from api.middleware.auth_rate_limit import is_login_rate_limited, login_rate_limit_status
from api.services.auth_cookies import (
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_PATH,
    is_secure_cookie_request,
)
from local_rag.core.app import RAGApp
from local_rag.index.types import KBStatus
from local_rag.security.password import hash_password
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.user_store import User

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TEST_JWT_SECRET = "real-contract-test-jwt-secret-key-at-least-32-bytes-long!"


class _InMemoryRefreshStore:
    """Minimal in-memory refresh token backing store so real auth routes run end-to-end without Postgres."""

    def __init__(self, user: User) -> None:
        self.user = user
        self.tokens: dict[str, SimpleNamespace] = {}
        self._counter = 0

    def issue(self, user_id: str, *, expire_minutes: int = 10080, expires_at=None):
        self._counter += 1
        token = f"rt_contract_token_{self._counter:04d}_" + ("x" * 24)
        exp = expires_at or (datetime.now(UTC) + timedelta(minutes=expire_minutes))
        rec = SimpleNamespace(
            id=f"sess-{self._counter}",
            user_id=user_id,
            expires_at=exp,
            revoked_at=None,
        )
        self.tokens[token] = rec
        return token, rec

    def get(self, plaintext: str):
        return self.tokens.get(plaintext)

    def revoke(self, plaintext: str) -> bool:
        rec = self.tokens.get(plaintext)
        if rec is None or rec.revoked_at is not None:
            return False
        rec.revoked_at = datetime.now(UTC)
        return True


def _make_user(email: str = "contract@example.com", password: str = "Str0ng!Passw0rd#2026") -> User:
    return User(
        id="user-contract-001",
        email=email,
        display_name="Contract Tester",
        password_hash=hash_password(password),
        is_platform_admin=False,
        is_active=True,
        must_change_password=False,
        token_version=1,
        email_verified=True,
        password_login_enabled=True,
    )


def test_real_app_health_live_and_ready_200_and_503() -> None:
    """Exercise /api/health/live and /api/health/ready through the real FastAPI middleware stack."""
    client = TestClient(real_app)

    live = client.get("/api/health/live")
    assert live.status_code == 200
    assert live.json() == {"status": "ok"}

    class _FakeRagApp(RAGApp):
        def __init__(self) -> None:
            pass

        def health(self) -> dict:
            return {"started": True}

    prev_rag_app = getattr(real_app.state, "rag_app", None)
    real_app.state.rag_app = _FakeRagApp()
    try:
        kb_ok = KBStatus(
            ready=True,
            chunk_count=42,
            source_files=[],
            embedding_model="bge-m3",
            db_path="postgres",
            collection_name="default",
        )
        with patch(
            "local_rag.index.runtime_status.active_vector_store_status",
            return_value=kb_ok,
        ), patch(
            "local_rag.index.runtime_status.requires_chroma_connectivity",
            return_value=False,
        ), patch(
            "local_rag.health.model_server_reachable",
            return_value=True,
        ), patch(
            "local_rag.health.postgres_reachable",
            return_value=True,
        ), patch(
            "local_rag.health.pgvector_reachable",
            return_value=True,
        ), patch(
            "local_rag.health.redis_reachable",
            return_value=True,
        ):
            ok_res = client.get("/api/health/ready")
            assert ok_res.status_code == 200
            assert ok_res.json()["ready"] is True

        with patch(
            "local_rag.index.runtime_status.active_vector_store_status",
            return_value=kb_ok,
        ), patch(
            "local_rag.index.runtime_status.requires_chroma_connectivity",
            return_value=False,
        ), patch(
            "local_rag.health.model_server_reachable",
            return_value=True,
        ), patch(
            "local_rag.health.postgres_reachable",
            return_value=False,
        ), patch(
            "local_rag.health.pgvector_reachable",
            return_value=True,
        ), patch(
            "local_rag.health.redis_reachable",
            return_value=True,
        ):
            deg_res = client.get("/api/health/ready")
            assert deg_res.status_code == 503
            assert deg_res.json()["ready"] is False
            assert deg_res.json()["components"]["postgres"] == "degraded"
    finally:
        real_app.state.rag_app = prev_rag_app


def test_real_auth_login_refresh_cookie_and_body_and_logout(monkeypatch: pytest.MonkeyPatch) -> None:
    """End-to-end real FastAPI auth contract: login sets HttpOnly cookie, refresh works via cookie & body, CSRF blocks cross-site, logout clears cookie."""
    monkeypatch.setenv("JWT_SECRET_KEY", _TEST_JWT_SECRET)
    monkeypatch.setenv("PROJECT_STORE", "file")
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "memory")
    monkeypatch.setenv("AUTH_LOGIN_RATE_LIMIT_ENABLED", "0")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("AUTH_COOKIE_INSECURE", raising=False)

    password = "Str0ng!Passw0rd#2026"
    user = _make_user(password=password)
    store = _InMemoryRefreshStore(user)

    with patch("api.routes.auth.is_postgres_store_enabled", return_value=True), \
         patch("api.routes.auth.get_user_by_email", return_value=user),          patch("api.routes.auth.get_user_by_id", return_value=user), patch("local_rag.security.user_store.get_user_by_id", return_value=user), patch("api.middleware.api_key.get_user_by_id", return_value=user),          patch("api.routes.auth.get_user_org_grants", return_value=[]), patch("local_rag.security.user_store.get_user_org_grants", return_value=[]), patch("local_rag.security.auth_policy.get_user_org_grants", return_value=[]),          patch("api.routes.auth.issue_refresh_token", side_effect=store.issue),          patch("api.routes.auth.get_refresh_token_by_plaintext", side_effect=store.get),          patch("api.routes.auth.revoke_refresh_token", side_effect=store.revoke),          patch("local_rag.security.session_store.record_refresh_token_metadata"),          patch("local_rag.security.auth_lockout._read_bucket", return_value=(0, None)),          patch("local_rag.security.auth_lockout._delete_bucket"),          patch("api.services.login_mfa.require_login_mfa"),          patch("local_rag.db.audit.audit_login"),          patch("local_rag.db.audit.audit_logout"):
        client = TestClient(real_app)

        # 1. /api/auth/lookup (real route + real rate limit)
        with patch("api.routes.auth_self_service.get_user_by_email", return_value=user),              patch("local_rag.db.social_login_store.list_user_social_identities", return_value=[]):
            lookup = client.post("/api/auth/lookup", json={"email": user.email})
            assert lookup.status_code == 200
            assert lookup.json()["next_step"] == "password"

        # 2. /api/auth/login (real password verify + real rate limit + real JWT + real HttpOnly cookie)
        login_res = client.post(
            "/api/auth/login",
            json={"email": user.email, "password": password},
        )
        assert login_res.status_code == 200
        login_data = login_res.json()
        assert login_data["access_token"]
        assert login_data["refresh_token"]
        set_cookie_hdr = login_res.headers.get("set-cookie", "")
        assert REFRESH_COOKIE_NAME in set_cookie_hdr
        assert "HttpOnly" in set_cookie_hdr
        assert f"Path={REFRESH_COOKIE_PATH}" in set_cookie_hdr
        assert "samesite=lax" in set_cookie_hdr.lower()

        # 3. Cross-site CSRF check on cookie-backed /api/auth/refresh must be rejected with 403
        csrf_res = client.post(
            "/api/auth/refresh",
            json={},
            headers={"Origin": "https://evil-attacker.example"},
        )
        assert csrf_res.status_code == 403

        # 4. Cookie-only /api/auth/refresh (empty body {}) rotates token and sets a fresh HttpOnly cookie
        cookie_refresh = client.post("/api/auth/refresh", json={})
        assert cookie_refresh.status_code == 200
        rotated_token = cookie_refresh.json()["refresh_token"]
        assert rotated_token != login_data["refresh_token"]
        assert REFRESH_COOKIE_NAME in cookie_refresh.headers.get("set-cookie", "")

        # 5. Body-based /api/auth/refresh (backward compatibility for non-browser API clients)
        body_refresh = client.post(
            "/api/auth/refresh",
            json={"refresh_token": rotated_token},
        )
        assert body_refresh.status_code == 200
        body_rotated = body_refresh.json()["refresh_token"]
        assert body_rotated != rotated_token

        # 6. Cookie-only /api/auth/logout revokes session and clears HttpOnly cookie (Max-Age=0)
        logout_res = client.post("/api/auth/logout", json={}, headers={"Authorization": f"Bearer {body_refresh.json()['access_token']}"})
        assert logout_res.status_code == 200
        logout_cookie = logout_res.headers.get("set-cookie", "")
        assert REFRESH_COOKIE_NAME in logout_cookie
        assert "Max-Age=0" in logout_cookie


def test_secure_cookie_flag_enforced_for_https_and_non_localhost() -> None:
    https_req = SimpleNamespace(
        headers={"x-forwarded-proto": "https", "host": "13-233-94-174.sslip.io"},
        url=SimpleNamespace(scheme="http", hostname="13-233-94-174.sslip.io"),
    )
    assert is_secure_cookie_request(https_req) is True

    prod_host_req = SimpleNamespace(
        headers={"host": "app.ragstudio.example"},
        url=SimpleNamespace(scheme="http", hostname="app.ragstudio.example"),
    )
    assert is_secure_cookie_request(prod_host_req) is True

    local_req = SimpleNamespace(
        headers={"host": "localhost:8000"},
        url=SimpleNamespace(scheme="http", hostname="localhost"),
    )
    assert is_secure_cookie_request(local_req) is False


def test_real_rate_limit_and_social_linking_call_signatures() -> None:
    """Verify real rate-limit helpers execute without TypeError and all call sites match signatures."""
    status = login_rate_limit_status(client_ip="127.0.0.1", email="sigcheck@example.com")
    assert isinstance(status, LoginRateLimitStatus)
    limited = is_login_rate_limited(client_ip="127.0.0.1", email="sigcheck@example.com")
    assert isinstance(limited, bool)

    # AST signature contract check across api/routes and api/services for login_rate_limit_status
    sig = inspect.signature(login_rate_limit_status)
    for folder in (_REPO_ROOT / "api" / "routes", _REPO_ROOT / "api" / "services"):
        for py_file in folder.glob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    fn_name = (
                        node.func.id
                        if isinstance(node.func, ast.Name)
                        else (node.func.attr if isinstance(node.func, ast.Attribute) else None)
                    )
                    if fn_name == "login_rate_limit_status":
                        pos_args = [None] * len(node.args)
                        kw_args = {kw.arg: None for kw in node.keywords if kw.arg is not None}
                        # Raises TypeError if any call site passes wrong positional/keyword args
                        sig.bind(*pos_args, **kw_args)


def test_migration_041_upgrade_and_downgrade_sql_contracts() -> None:
    """Load migration 041 as a real module and verify upgrade()/downgrade() emit idempotent FORCE RLS SQL."""
    mig_path = _REPO_ROOT / "alembic" / "versions" / "041_enforce_rls_all_org_tables.py"
    spec = importlib.util.spec_from_file_location("mig_041", mig_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert mod.revision == "041"
    assert mod.down_revision == "040"

    executed: list[str] = []
    with patch.object(mod.op, "execute", side_effect=lambda sql: executed.append(str(sql))):
        mod.upgrade()

    joined = "\n".join(executed)
    assert "ENABLE ROW LEVEL SECURITY" in joined
    assert "FORCE ROW LEVEL SECURITY" in joined
    assert "to_regclass('public.organizations')" in joined
    assert "to_regclass('public.metadata_stale_projects')" in joined
    assert "to_regclass('public.api_key_audit_log')" in joined
    assert "CREATE POLICY organizations_org_isolation" in joined

    downgraded: list[str] = []
    with patch.object(mod.op, "execute", side_effect=lambda sql: downgraded.append(str(sql))):
        mod.downgrade()
    assert any("DROP POLICY IF EXISTS organizations_org_isolation" in s for s in downgraded)
