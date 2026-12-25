"""Targeted security and correctness regression tests for Wave A (all 5 P0 fixes)."""

from __future__ import annotations

import base64
import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api.routes import auth, auth_passkeys, citation_preview
from api.services import ingest_file_delete, passkeys as passkeys_svc
from local_rag.connectors.base import ConnectorConfig, ConnectorError
from local_rag.connectors.store import create_connector_source
from local_rag.connectors.store_items import upsert_synced_item
from local_rag.connectors.web_crawler import (
    SSRFBlockedError,
    WebCrawlerConnector,
    _PINNED_HOST_IPS,
    _PinnedIPNetworkBackend,
    resolve_and_validate_crawl_url,
    url_matches_allowed_prefix,
)
from local_rag.db import postgres as pg_db
from local_rag.db.passkey_store import PasskeyRecord
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.request_principal import (
    RequestPrincipal,
    bind_request_principal,
    reset_request_principal,
)
from local_rag.security.user_store import User


def _make_user(*, user_id: str = "u-1", email: str = "alice@example.test") -> User:
    return User(
        id=user_id,
        email=email,
        display_name="Alice",
        password_hash=None,
        is_platform_admin=False,
        is_active=True,
        token_version=1,
        must_change_password=False,
        password_changed_at=None,
        password_login_enabled=False,
        email_verified=True,
    )


def _public_dns_resolver(host: str, port: int, **_: object) -> list[object]:
    return [(2, 1, 6, "", ("93.184.216.34", port))]


# =============================================================================
# P0-1: Citation preview per-document connector ACL enforcement
# =============================================================================


def test_p0_1_citation_preview_enforces_connector_document_acl(
    isolated_projects: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id = "proj-acl-p01"
    org_id = "org-acl-p01"
    connector_id = "conn_gdrive_1"
    doc_name = "conn_gdrive_1__Board_Memo__deadbeef1234.md"

    conn_dir = isolated_projects / project_id / "uploads" / "connectors" / connector_id
    conn_dir.mkdir(parents=True, exist_ok=True)
    doc_file = conn_dir / doc_name
    doc_file.write_text("# Confidential Board Memo\nQ4 M&A plans.", encoding="utf-8")

    monkeypatch.setenv("PROJECT_STORE", "yaml")
    monkeypatch.setattr(
        citation_preview,
        "assert_project_read_access",
        lambda _pid: None,
    )
    monkeypatch.setattr(
        citation_preview,
        "resolve_project_org_context",
        lambda _pid: (org_id, None),
    )

    created_conn = create_connector_source(
        org_id=org_id,
        project_id=project_id,
        connector_type="google_drive",
        name="Test Drive",
        config={},
        credentials={"access_token": "tok"},
    )
    connector_id = created_conn["connector_id"]
    conn_dir = isolated_projects / project_id / "uploads" / "connectors" / connector_id
    conn_dir.mkdir(parents=True, exist_ok=True)
    doc_name = f"{connector_id}__Board_Memo__deadbeef1234.md"
    doc_file = conn_dir / doc_name
    doc_file.write_text("# Confidential Board Memo\nQ4 M&A plans.", encoding="utf-8")

    upsert_synced_item(
        org_id=org_id,
        project_id=project_id,
        connector_id=connector_id,
        external_id="gdrive:file-1",
        content_hash="abc",
        doc_name=doc_name,
        title="Board Memo",
        source_url="https://drive.google.com/file/d/file-1",
        visibility="restricted",
        acl={"visibility": "restricted", "acl_emails": ["alice@acme.com"], "acl_roles": []},
    )

    app = FastAPI()
    app.include_router(citation_preview.router)
    app.dependency_overrides[citation_preview.require_project_reader_in_org] = lambda: project_id
    client = TestClient(app)

    # 1. Unauthorized project reader is blocked via direct connector path AND basename rglob
    tok = bind_request_principal(
        RequestPrincipal(user_id="u-bob", email="bob@acme.com", is_platform_admin=False)
    )
    try:
        r_direct = client.get(
            f"/api/projects/{project_id}/documents/connectors/{connector_id}/{doc_name}/preview"
        )
        assert r_direct.status_code == 403

        r_basename = client.get(f"/api/projects/{project_id}/documents/{doc_name}/preview")
        assert r_basename.status_code == 403
    finally:
        reset_request_principal(tok)

    # 2. Authorized reader can preview the document
    tok = bind_request_principal(
        RequestPrincipal(user_id="u-alice", email="alice@acme.com", is_platform_admin=False)
    )
    try:
        r_ok = client.get(f"/api/projects/{project_id}/documents/{doc_name}/preview")
        assert r_ok.status_code == 200
        assert "Confidential Board Memo" in r_ok.json()["text"]
    finally:
        reset_request_principal(tok)

    # 3. Fail closed if ACL lookup errors on a connector document
    tok = bind_request_principal(
        RequestPrincipal(user_id="u-alice", email="alice@acme.com", is_platform_admin=False)
    )
    try:
        with patch.object(
            citation_preview,
            "get_synced_item_by_doc_name",
            side_effect=RuntimeError("db down"),
        ):
            r_err = client.get(f"/api/projects/{project_id}/documents/{doc_name}/preview")
            assert r_err.status_code == 403
    finally:
        reset_request_principal(tok)

    # 4. Fail closed if connector file on disk has no synced item row
    orphan = conn_dir / "conn_gdrive_1__Orphan__0000.md"
    orphan.write_text("untracked", encoding="utf-8")
    tok = bind_request_principal(
        RequestPrincipal(user_id="u-alice", email="alice@acme.com", is_platform_admin=False)
    )
    try:
        r_orphan = client.get(
            f"/api/projects/{project_id}/documents/connectors/{connector_id}/{orphan.name}/preview"
        )
        assert r_orphan.status_code == 403
    finally:
        reset_request_principal(tok)


# =============================================================================
# P0-2: Non-superuser runtime Postgres role & Alembic 046 grants
# =============================================================================


def test_p0_2_migration_046_defines_runtime_role_and_grants() -> None:
    mig_path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "046_runtime_role_and_grants.py"
    )
    assert mig_path.is_file()
    spec = importlib.util.spec_from_file_location("mig_046", mig_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert mod.revision == "046"
    assert mod.down_revision == "045"

    executed_sql: list[str] = []
    with patch.object(mod.op, "execute", side_effect=lambda sql: executed_sql.append(str(sql))):
        mod.upgrade()

    combined = "\n".join(executed_sql)
    assert "smartd_runtime" in combined
    assert "NOSUPERUSER" in combined
    assert "NOBYPASSRLS" in combined
    for table in (
        "connector_sources",
        "connector_synced_items",
        "connector_sync_runs",
        "user_passkeys",
        "webauthn_challenges",
    ):
        assert table in combined


def test_p0_2_ensure_schema_skips_reset_role_for_non_superuser_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pg_db, "_schema_ready", False)
    executed: list[str] = []

    class _FakeConn:
        def execute(self, sql: str, *args: object) -> MagicMock:
            executed.append(str(sql).strip())
            res = MagicMock()
            if "alembic_version" in sql:
                res.fetchone.return_value = (True,)
            elif "pg_roles" in sql:
                res.fetchone.return_value = ("smartd_runtime", False, False)
            return res

        def commit(self) -> None:
            executed.append("COMMIT")

    fake_conn = _FakeConn()
    with (
        patch("local_rag.db.migrate_legacy.migrate_legacy_api_keys"),
        patch("local_rag.db.migrate_legacy.migrate_legacy_workspace_nodes"),
        patch("local_rag.db.migrate_legacy.migrate_env_api_keys_to_postgres"),
        patch("local_rag.db.project_org_repair.repair_project_org_ids"),
        patch("local_rag.db.rls.configure_connection_rls") as cfg_rls,
        patch("local_rag.db.rls.get_connection_rls_context", return_value=(False, "org-1")),
        patch.object(pg_db, "grant_runtime_roles") as grant_mock,
    ):
        pg_db.ensure_schema(fake_conn)

    assert not any("RESET ROLE" in s for s in executed)
    grant_mock.assert_not_called()
    # Restores prior tenant RLS context after init
    assert cfg_rls.call_args_list[-1].kwargs == {"bypass_rls": False, "org_id": "org-1"}
    monkeypatch.setattr(pg_db, "_schema_ready", False)


def test_p0_2_runtime_role_security_check_warns_and_fails_in_strict_prod(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _SuperConn:
        def execute(self, _sql: str, *_args: object) -> MagicMock:
            res = MagicMock()
            res.fetchone.return_value = ("smartd", True, True)
            return res

    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("POSTGRES_REQUIRE_NON_SUPERUSER_RUNTIME", raising=False)
    assert pg_db.check_runtime_role_security(_SuperConn()) is False

    monkeypatch.setenv("POSTGRES_REQUIRE_NON_SUPERUSER_RUNTIME", "true")
    with pytest.raises(RuntimeError, match="elevated privileges"):
        pg_db.check_runtime_role_security(_SuperConn())


# =============================================================================
# P0-3: Passkey anti-enumeration, UV/MFA enforcement & fail-closed origin
# =============================================================================


def test_p0_3_passkey_login_options_no_enumeration_and_uv_required(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WEBAUTHN_ORIGIN", "https://app.example.com")
    monkeypatch.setenv("WEBAUTHN_RP_ID", "app.example.com")

    app = FastAPI()
    app.include_router(auth_passkeys.router)
    client = TestClient(app)

    with (
        patch.object(auth_passkeys, "_ensure_identity_ready"),
        patch.object(auth_passkeys, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(passkeys_svc, "create_webauthn_challenge"),
    ):
        r_existing = client.post("/api/auth/passkeys/login/options", json={"email": "alice@example.test"})
        r_missing = client.post("/api/auth/passkeys/login/options", json={"email": "nobody@example.test"})

    assert r_existing.status_code == 200
    assert r_missing.status_code == 200
    opt_a = r_existing.json()["options"]
    opt_b = r_missing.json()["options"]
    assert not opt_a.get("allowCredentials")
    assert not opt_b.get("allowCredentials")
    assert opt_a["userVerification"] == "required"
    assert opt_b["userVerification"] == "required"
    assert opt_a["rpId"] == opt_b["rpId"] == "app.example.com"


def test_p0_3_passkey_verify_requires_uv_and_enforces_mfa_when_uv_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WEBAUTHN_ORIGIN", "https://app.example.com")
    monkeypatch.setenv("WEBAUTHN_RP_ID", "app.example.com")

    user = _make_user()
    pk = PasskeyRecord(
        id="pk-1",
        user_id=user.id,
        credential_id="Y3JlZC0x",
        public_key="cHViLTE",
        sign_count=1,
        transports=["internal"],
        name="Key",
        aaguid=None,
        created_at=datetime.now(UTC),
        last_used_at=None,
    )
    client_data = base64.urlsafe_b64encode(
        json.dumps({"type": "webauthn.get", "challenge": "chal-1", "origin": "https://app.example.com"}).encode()
    ).decode().rstrip("=")

    app = FastAPI()
    app.include_router(auth_passkeys.router)
    client = TestClient(app)

    fake_pair = auth.TokenResponse(access_token="acc-1", refresh_token="ref-1", expires_in=900)
    with (
        patch.object(auth_passkeys, "_ensure_identity_ready"),
        patch.object(auth_passkeys, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(passkeys_svc, "consume_webauthn_challenge", return_value={"kind": "login"}),
        patch.object(passkeys_svc, "get_passkey_by_credential_id", return_value=pk),
        patch.object(passkeys_svc, "get_user_by_id", return_value=user),
        patch.object(passkeys_svc, "get_user_org_grants", return_value=[]),
        patch.object(
            passkeys_svc.webauthn,
            "verify_authentication_response",
            return_value=SimpleNamespace(new_sign_count=2, user_verified=False),
        ) as verify_mock,
        patch.object(passkeys_svc, "update_passkey_sign_count"),
        patch.object(
            auth_passkeys,
            "require_login_mfa",
            side_effect=HTTPException(status_code=401, detail={"code": "mfa_required"}),
        ) as mfa_mock,
        patch.object(auth_passkeys, "_issue_token_pair", return_value=fake_pair) as issue_mock,
    ):
        r = client.post(
            "/api/auth/passkeys/login/verify",
            json={"credential": {"id": pk.credential_id, "response": {"clientDataJSON": client_data}}},
        )

    assert r.status_code == 401
    assert verify_mock.call_args.kwargs["require_user_verification"] is True
    mfa_mock.assert_called_once()
    issue_mock.assert_not_called()


def test_p0_3_resolve_webauthn_rp_fails_closed_in_prod_and_non_localhost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WEBAUTHN_ORIGIN", raising=False)
    monkeypatch.delenv("WEBAUTHN_RP_ID", raising=False)

    fake_req = SimpleNamespace(
        headers={"origin": "https://evil.example.com", "host": "evil.example.com"},
        url=SimpleNamespace(scheme="https", netloc="evil.example.com"),
    )

    # Production without env vars -> 503
    monkeypatch.setenv("ENV", "production")
    with pytest.raises(HTTPException) as exc_prod:
        passkeys_svc.resolve_webauthn_rp(fake_req)  # type: ignore[arg-type]
    assert exc_prod.value.status_code == 503

    # Non-production with non-localhost Origin -> 503
    monkeypatch.setenv("ENV", "development")
    with pytest.raises(HTTPException) as exc_evil:
        passkeys_svc.resolve_webauthn_rp(fake_req)  # type: ignore[arg-type]
    assert exc_evil.value.status_code == 503

    # Non-production with localhost Origin -> allowed
    local_req = SimpleNamespace(
        headers={"origin": "http://localhost:3000", "host": "localhost:3000"},
        url=SimpleNamespace(scheme="http", netloc="localhost:3000"),
    )
    rp_id, _rp_name, origin = passkeys_svc.resolve_webauthn_rp(local_req)  # type: ignore[arg-type]
    assert rp_id == "localhost"
    assert origin == "http://localhost:3000"


# =============================================================================
# P0-4: Web crawler DNS-pinning, streaming byte cap & strict allowed_prefix
# =============================================================================


def test_p0_4_strict_allowed_prefix_blocks_lookalike_domains_and_paths() -> None:
    assert url_matches_allowed_prefix("https://example.com/docs/intro", "https://example.com/docs") is True
    assert url_matches_allowed_prefix("https://example.com/docs", "https://example.com/docs") is True
    assert url_matches_allowed_prefix("https://example.com.evil.com/docs", "https://example.com") is False
    assert url_matches_allowed_prefix("https://example.com/docs-secret/page", "https://example.com/docs") is False
    assert url_matches_allowed_prefix("http://example.com/docs", "https://example.com/docs") is False
    assert url_matches_allowed_prefix("https://example.com:8443/docs", "https://example.com/docs") is False


def test_p0_4_pinned_network_backend_dials_validated_ip_not_hostname() -> None:
    url, pinned_ip = resolve_and_validate_crawl_url(
        "https://rebind.example.com/data",
        resolver=_public_dns_resolver,
    )
    assert url == "https://rebind.example.com/data"
    assert pinned_ip == "93.184.216.34"

    backend = _PinnedIPNetworkBackend()

    # Unpinned context fails closed
    with pytest.raises(SSRFBlockedError):
        backend.connect_tcp("rebind.example.com", 443)

    # Pinned context dials the pre-validated IP directly (zero second DNS lookup)
    tok = _PINNED_HOST_IPS.set({"rebind.example.com": pinned_ip})
    try:
        with patch("httpcore.SyncBackend.connect_tcp", return_value=MagicMock()) as super_connect:
            backend.connect_tcp("rebind.example.com", 443)
            super_connect.assert_called_once()
            assert super_connect.call_args.args[0] == "93.184.216.34"
            assert super_connect.call_args.args[1] == 443

        with pytest.raises(SSRFBlockedError):
            backend.connect_tcp("other.example.com", 443)
    finally:
        _PINNED_HOST_IPS.reset(tok)


def test_p0_4_streaming_byte_cap_aborts_oversized_responses() -> None:
    class _ChunkedOversizedStream(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(8):
                yield b"A" * 512

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/huge-header":
            return httpx.Response(200, headers={"Content-Length": "99999999"}, content=b"x")
        if request.url.path == "/huge-stream":
            return httpx.Response(200, stream=_ChunkedOversizedStream())
        return httpx.Response(200, content=b"small ok")

    cfg = ConnectorConfig(
        connector_id="conn_web_cap",
        org_id="org-1",
        project_id="proj-1",
        connector_type="web_crawler",
        name="Cap Test",
        config={"start_url": "https://docs.example.com/huge-header"},
    )
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    conn = WebCrawlerConnector(
        cfg,
        http_client=client,
        dns_resolver=_public_dns_resolver,
        max_response_bytes=1024,
    )

    with pytest.raises(ConnectorError, match="exceeds maximum allowed size"):
        conn._safe_get("https://docs.example.com/huge-header")

    with pytest.raises(ConnectorError, match="exceeded maximum allowed size"):
        conn._safe_get("https://docs.example.com/huge-stream")

    resp, _ = conn._safe_get("https://docs.example.com/ok")
    assert resp.status_code == 200
    assert resp.text == "small ok"


# =============================================================================
# P0-5: delete_ingest_file removes BOTH indexed chunks and upload file
# =============================================================================


def test_p0_5_delete_ingest_file_removes_indexed_chunks_and_upload_file(
    isolated_projects: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id = "proj-del-p05"
    org_id = "org-del-p05"
    uploads = isolated_projects / project_id / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    doc_path = uploads / "report.pdf"
    doc_path.write_bytes(b"%PDF-1.4 dummy")

    monkeypatch.setattr(ingest_file_delete, "load_manifest", lambda _pid: SimpleNamespace(project_id=project_id))
    monkeypatch.setattr(ingest_file_delete, "ingest_job_is_running", lambda *a, **kw: False)
    monkeypatch.setattr(ingest_file_delete, "resolve_project_org_context", lambda _pid: (org_id, "node-1"))

    with (
        patch(
            "local_rag.workspace.explorer.delete_scope_document",
            return_value={
                "org_id": org_id,
                "project_id": project_id,
                "source": "report.pdf",
                "deleted_chunks": 12,
                "removed_upload": False,
            },
        ) as del_scope_mock,
        patch("local_rag.db.audit.audit_log"),
    ):
        res = ingest_file_delete.delete_ingest_file(
            project_id=project_id,
            filename="report.pdf",
            org_id=org_id,
        )

    del_scope_mock.assert_called_once_with(
        org_id=org_id,
        project_id=project_id,
        source="report.pdf",
        remove_upload=False,
    )
    assert res["status"] == "deleted"
    assert res["from"] == "index_and_staging"
    assert res["deleted_chunks"] == 12
    assert res["removed_upload"] is True
    assert not doc_path.exists()
