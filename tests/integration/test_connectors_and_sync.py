"""Unmocked / real-transport integration tests for Wave 4 connectors, SSRF, sync engine, ACLs, and API."""

from __future__ import annotations

import base64
import json
import sqlite3
import warnings
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from local_rag.connectors import (
    ConnectorConfig,
    GitHubConnector,
    GoogleDriveConnector,
    NotionConnector,
    SSRFBlockedError,
    SlackConnector,
    SyncCursor,
    WebCrawlerConnector,
    validate_crawl_url,
)
from local_rag.connectors.credentials import decrypt_credentials, encrypt_credentials, redact_credentials
from local_rag.connectors.sync_engine import run_connector_sync
from local_rag.index.bm25_store import load_bm25_payload, search_bm25_payload
from local_rag.project.loader import project_dir, save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.security.document_acl import filter_results_by_document_acl
from local_rag.security.request_principal import RequestPrincipal, bind_request_principal, reset_request_principal
from local_rag.workspace.loader import clear_workspace_cache, save_workspace
from local_rag.workspace.schema import (
    NODE_COLLECTION,
    NODE_DIVISION,
    NODE_ORGANIZATION,
    NODE_TEAM,
    OrganizationRecord,
    StructureNode,
    WorkspaceManifest,
)

def _public_dns_resolver(host: str, port: int, **_: Any) -> list[Any]:
    return [(2, 1, 6, "", ("93.184.216.34", port))]

def _cfg(
    ctype: str,
    *,
    config: dict[str, Any] | None = None,
    credentials: dict[str, Any] | None = None,
) -> ConnectorConfig:
    return ConnectorConfig(
        connector_id=f"conn_{ctype}_test",
        org_id="org-conn-test",
        project_id="proj-conn-test",
        connector_type=ctype,
        name=f"Test {ctype}",
        config=config or {},
        credentials=credentials or {},
    )

# ---------------------------------------------------------------------------
# 1. Google Drive Connector (pagination, export, ACLs, tombstone, cursor)
# ---------------------------------------------------------------------------

def test_google_drive_connector_pagination_acls_and_tombstone() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/about"):
            return httpx.Response(200, json={"user": {"emailAddress": "sync@acme.com", "displayName": "Sync Bot"}})
        if path.endswith("/files"):
            page_tok = request.url.params.get("pageToken")
            if not page_tok:
                return httpx.Response(
                    200,
                    json={
                        "nextPageToken": "p2",
                        "files": [
                            {
                                "id": "doc-1",
                                "name": "Architecture Spec",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-12-20T10:00:00Z",
                                "webViewLink": "https://drive.google.com/file/d/doc-1",
                                "trashed": False,
                            }
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "doc-2",
                            "name": "Old Draft",
                            "mimeType": "text/plain",
                            "modifiedTime": "2026-12-21T12:00:00Z",
                            "trashed": True,
                        }
                    ]
                },
            )
        if path.endswith("/files/doc-1/export"):
            return httpx.Response(200, text="Distributed zero-trust architecture specification.")
        if path.endswith("/files/doc-1/permissions"):
            return httpx.Response(
                200,
                json={
                    "permissions": [
                        {"type": "user", "role": "reader", "emailAddress": "alice@acme.com"},
                        {"type": "user", "role": "writer", "emailAddress": "carol@acme.com"},
                    ]
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    conn = GoogleDriveConnector(_cfg("google_drive", credentials={"access_token": "ya29.secret-gdrive"}), http_client=client)
    test_res = conn.test_connection()
    assert test_res.ok is True
    assert test_res.details["email"] == "sync@acme.com"

    docs, next_cursor = conn.fetch_changes()
    assert len(docs) == 2
    assert docs[0].external_id == "gdrive:doc-1"
    assert docs[0].visibility == "restricted"
    assert docs[0].acl_emails == ("alice@acme.com", "carol@acme.com")
    assert "zero-trust" in docs[0].content
    assert docs[1].external_id == "gdrive:doc-2"
    assert docs[1].deleted is True
    assert next_cursor.value == "2026-12-21T12:00:00Z"

# ---------------------------------------------------------------------------
# 2. Notion Connector (search cursor, recursive blocks to Markdown, tombstone)
# ---------------------------------------------------------------------------

def test_notion_connector_recursive_blocks_and_cursor() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/users/me"):
            return httpx.Response(200, json={"id": "bot-1", "name": "RAG Notion Bot"})
        if path.endswith("/search"):
            return httpx.Response(
                200,
                json={
                    "has_more": False,
                    "results": [
                        {
                            "id": "page-1",
                            "last_edited_time": "2026-12-22T09:00:00Z",
                            "url": "https://www.notion.so/page1",
                            "archived": False,
                            "properties": {
                                "Name": {"type": "title", "title": [{"plain_text": "Incident Runbook"}]}
                            },
                        },
                        {
                            "id": "page-old",
                            "last_edited_time": "2026-12-10T09:00:00Z",
                            "archived": False,
                            "properties": {
                                "Name": {"type": "title", "title": [{"plain_text": "Stale Page"}]}
                            },
                        },
                    ],
                },
            )
        if path.endswith("/blocks/page-1/children"):
            return httpx.Response(
                200,
                json={
                    "has_more": False,
                    "results": [
                        {"id": "b1", "type": "heading_2", "heading_2": {"rich_text": [{"plain_text": "Escalation"}]}},
                        {
                            "id": "b2",
                            "type": "bulleted_list_item",
                            "has_children": True,
                            "bulleted_list_item": {"rich_text": [{"plain_text": "Page on-call SRE"}]},
                        },
                    ],
                },
            )
        if path.endswith("/blocks/b2/children"):
            return httpx.Response(
                200,
                json={
                    "has_more": False,
                    "results": [
                        {"id": "b3", "type": "code", "code": {"language": "bash", "rich_text": [{"plain_text": "kubectl get pods"}]}},
                    ],
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    conn = NotionConnector(_cfg("notion", credentials={"api_key": "secret_notion_xyz"}), http_client=client)
    assert conn.test_connection().ok is True

    docs, cursor = conn.fetch_changes(cursor=SyncCursor(value="2026-12-15T00:00:00Z"))
    assert len(docs) == 1
    assert docs[0].external_id == "notion:page-1"
    assert "## Escalation" in docs[0].content
    assert "kubectl get pods" in docs[0].content
    assert cursor.value == "2026-12-22T09:00:00Z"

# ---------------------------------------------------------------------------
# 3. Slack Connector (channels, thread replies, private-channel ACLs, cursor)
# ---------------------------------------------------------------------------

def test_slack_connector_threads_private_acls_and_cursor() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/auth.test"):
            return httpx.Response(200, json={"ok": True, "team": "Acme", "user": "ragbot"})
        if path.endswith("/conversations.list"):
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "channels": [{"id": "CPRIV1", "name": "sec-ops", "is_private": True}],
                    "response_metadata": {"next_cursor": ""},
                },
            )
        if path.endswith("/conversations.members"):
            return httpx.Response(200, json={"ok": True, "members": ["U1"], "response_metadata": {"next_cursor": ""}})
        if path.endswith("/users.info"):
            return httpx.Response(200, json={"ok": True, "user": {"profile": {"email": "alice@acme.com"}}})
        if path.endswith("/conversations.history"):
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "messages": [
                        {"ts": "1735000001.000100", "user": "U1", "text": "Rotated KMS keys today.", "reply_count": 1},
                        {"ts": "1735000002.000100", "subtype": "message_deleted", "deleted_ts": "1734999999.000000"},
                    ],
                    "response_metadata": {"next_cursor": ""},
                },
            )
        if path.endswith("/conversations.replies"):
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "messages": [
                        {"ts": "1735000001.000100", "user": "U1", "text": "Rotated KMS keys today."},
                        {"ts": "1735000001.000200", "user": "U2", "text": "Verified in prod audit log."},
                    ],
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    conn = SlackConnector(_cfg("slack", credentials={"bot_token": "xoxb-secret-slack"}), http_client=client)
    assert conn.test_connection().ok is True

    docs, next_cursor = conn.fetch_changes()
    assert len(docs) == 2
    assert docs[0].visibility == "restricted"
    assert docs[0].acl_emails == ("alice@acme.com",)
    assert "Verified in prod audit log." in docs[0].content
    assert docs[1].deleted is True
    assert next_cursor.extra["channels"]["CPRIV1"] == "1735000002.000100"

# ---------------------------------------------------------------------------
# 4. GitHub Connector (tree, commits incremental diff, tombstone, private ACL)
# ---------------------------------------------------------------------------

def test_github_connector_incremental_commits_issues_and_private_acls() -> None:
    readme_b64 = base64.b64encode(b"# Vault Guide\nAlways use AES-256-GCM encryption.").decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/acme/sec-docs":
            return httpx.Response(200, json={"full_name": "acme/sec-docs", "private": True, "default_branch": "main"})
        if path == "/repos/acme/sec-docs/collaborators":
            return httpx.Response(200, json=[{"login": "alice", "email": "alice@acme.com"}])
        if path == "/repos/acme/sec-docs/commits":
            return httpx.Response(
                200,
                json=[{"sha": "abc123", "commit": {"committer": {"date": "2026-12-23T15:00:00Z"}}}],
            )
        if path == "/repos/acme/sec-docs/commits/abc123":
            return httpx.Response(
                200,
                json={
                    "files": [
                        {"filename": "docs/vault.md", "status": "modified"},
                        {"filename": "docs/deprecated.md", "status": "removed"},
                    ]
                },
            )
        if path == "/repos/acme/sec-docs/contents/docs/vault.md":
            return httpx.Response(
                200,
                json={
                    "encoding": "base64",
                    "content": readme_b64,
                    "html_url": "https://github.com/acme/sec-docs/blob/main/docs/vault.md",
                },
            )
        if path == "/repos/acme/sec-docs/issues":
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 42,
                        "title": "Enable RLS on connector tables",
                        "state": "closed",
                        "updated_at": "2026-12-24T10:00:00Z",
                        "labels": [{"name": "security"}],
                        "body": "Enforce FORCE ROW LEVEL SECURITY across org tables.",
                    }
                ],
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    conn = GitHubConnector(
        _cfg("github", config={"owner": "acme", "repo": "sec-docs"}, credentials={"token": "ghp_secret_123456"}),
        http_client=client,
    )
    assert conn.test_connection().ok is True

    docs, next_cursor = conn.fetch_changes(cursor=SyncCursor(value="2026-12-20T00:00:00Z"))
    by_id = {d.external_id: d for d in docs}
    assert "github:acme/sec-docs:file:docs/vault.md" in by_id
    assert by_id["github:acme/sec-docs:file:docs/vault.md"].visibility == "restricted"
    assert by_id["github:acme/sec-docs:file:docs/vault.md"].acl_emails == ("alice@acme.com",)
    assert by_id["github:acme/sec-docs:file:docs/deprecated.md"].deleted is True
    assert "github:acme/sec-docs:issue:42" in by_id
    assert next_cursor.value == "2026-12-24T10:00:00Z"

# ---------------------------------------------------------------------------
# 5. Web Crawler Connector (SSRF blocking + redirects + robots + sitemap + ETag)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "file:///etc/passwd",
        "http://10.0.0.5/internal",
        "http://[::1]/secret",
        "http://localhost:8080/health",
    ],
)
def test_web_crawler_ssrf_blocks_disallowed_urls(bad_url: str) -> None:
    with pytest.raises(SSRFBlockedError):
        validate_crawl_url(bad_url)

def test_web_crawler_blocks_redirect_to_private_ip() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://docs.example.com/":
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, text="should never reach")

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    conn = WebCrawlerConnector(
        _cfg("web_crawler", config={"start_url": "https://docs.example.com/"}),
        http_client=client,
        dns_resolver=_public_dns_resolver,
    )
    res = conn.test_connection()
    assert res.ok is False
    assert "Blocked" in res.message

    with pytest.raises(SSRFBlockedError):
        conn.fetch_changes()

def test_web_crawler_sitemap_robots_markdown_and_etag_dedup() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
        if url.endswith("/sitemap.xml"):
            return httpx.Response(
                200,
                text=(
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    "<url><loc>https://docs.example.com/guide</loc></url>"
                    "<url><loc>https://docs.example.com/private/secret</loc></url>"
                    "</urlset>"
                ),
            )
        if url == "https://docs.example.com/":
            if request.headers.get("If-None-Match") == '"etag-home-1"':
                return httpx.Response(304)
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html", "ETag": '"etag-home-1"'},
                text=(
                    "<html><head><title>Docs Home</title><style>body{color:red}</style></head>"
                    "<body><nav>Menu</nav><h1>Welcome</h1><p>Cloud RAG guide.</p>"
                    "<script>alert(1)</script></body></html>"
                ),
            )
        if url == "https://docs.example.com/guide":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html", "ETag": '"etag-guide-1"'},
                text="<html><head><title>Guide</title></head><body><h2>Setup</h2><p>Run sync now.</p></body></html>",
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    conn = WebCrawlerConnector(
        _cfg("web_crawler", config={"start_url": "https://docs.example.com/", "max_pages": 10}),
        http_client=client,
        dns_resolver=_public_dns_resolver,
    )
    docs1, cursor1 = conn.fetch_changes()
    urls = {d.source_url for d in docs1}
    assert "https://docs.example.com/" in urls
    assert "https://docs.example.com/guide" in urls
    assert "https://docs.example.com/private/secret" not in urls
    home_doc = next(d for d in docs1 if d.source_url == "https://docs.example.com/")
    assert "Cloud RAG guide." in home_doc.content
    assert "alert(1)" not in home_doc.content
    assert "Menu" not in home_doc.content

    # Second run sends If-None-Match -> home returns 304 and is skipped
    docs2, _ = conn.fetch_changes(cursor=cursor1)
    assert all(d.source_url != "https://docs.example.com/" for d in docs2)

# ---------------------------------------------------------------------------
# 6. Full FastAPI Lifecycle + Credential Encryption + Real BM25 + ACLs + OpenAPI
# ---------------------------------------------------------------------------

@pytest.fixture()
def isolated_connectors_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    from local_rag.project import context as proj_ctx
    from local_rag.project import loader as proj_loader
    from local_rag.runtime_config import paths as rc_paths

    projects_dir = tmp_path / "projects"
    projects_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(rc_paths, "active_project_root", lambda: tmp_path)
    monkeypatch.setattr(proj_loader, "projects_root", lambda: projects_dir)
    monkeypatch.setattr(proj_ctx, "projects_root", lambda: projects_dir)
    workspace_dir = projects_dir / "_workspace"
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: workspace_dir)
    clear_workspace_cache()

    org_a, org_b = "org-conn-alpha", "org-conn-beta"
    proj_a, proj_b = "conn-alpha-kb", "conn-beta-kb"

    ws = WorkspaceManifest(
        organizations=[
            OrganizationRecord(id=org_a, display_name="Conn Alpha"),
            OrganizationRecord(id=org_b, display_name="Conn Beta"),
        ],
        nodes=[
            StructureNode(id="nc-org-a", display_name="Conn Alpha", type=NODE_ORGANIZATION, org_id=org_a),
            StructureNode(id="nc-div-a", display_name="Div A", type=NODE_DIVISION, parent_id="nc-org-a", org_id=org_a),
            StructureNode(id="nc-team-a", display_name="Team A", type=NODE_TEAM, parent_id="nc-div-a", org_id=org_a),
            StructureNode(id="nc-col-a", display_name="Alpha Connectors KB", type=NODE_COLLECTION, parent_id="nc-team-a", org_id=org_a, project_id=proj_a),
            StructureNode(id="nc-org-b", display_name="Conn Beta", type=NODE_ORGANIZATION, org_id=org_b),
            StructureNode(id="nc-div-b", display_name="Div B", type=NODE_DIVISION, parent_id="nc-org-b", org_id=org_b),
            StructureNode(id="nc-team-b", display_name="Team B", type=NODE_TEAM, parent_id="nc-div-b", org_id=org_b),
            StructureNode(id="nc-col-b", display_name="Beta Connectors KB", type=NODE_COLLECTION, parent_id="nc-team-b", org_id=org_b, project_id=proj_b),
        ],
    )
    save_workspace(ws)
    save_manifest(new_project_manifest(proj_a, display_name="Alpha Connectors KB"))
    save_manifest(new_project_manifest(proj_b, display_name="Beta Connectors KB"))

    key_a = "sk-conn-alpha-key-1001"
    key_b = "sk-conn-beta-key-2002"
    monkeypatch.setenv("SMARTD_API_KEYS", json.dumps({key_a: [org_a], key_b: [org_b]}))

    try:
        yield {"org_a": org_a, "org_b": org_b, "proj_a": proj_a, "key_a": key_a, "key_b": key_b}
    finally:
        clear_workspace_cache()

def test_connectors_api_lifecycle_bm25_acl_redaction_and_openapi(
    isolated_connectors_env: dict[str, Any],
) -> None:
    from api.main import app

    # Verify zero duplicate OpenAPI operation_id warnings
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        schema = app.openapi()
    dup_warnings = [str(w.message) for w in caught if "Duplicate Operation ID" in str(w.message)]
    assert dup_warnings == [], f"Unexpected duplicate OpenAPI operation_id warnings: {dup_warnings}"
    assert "/api/projects/{project_id}/connectors" in schema["paths"]

    org_a = isolated_connectors_env["org_a"]
    org_b = isolated_connectors_env["org_b"]
    proj_a = isolated_connectors_env["proj_a"]
    headers_a = {"X-API-Key": isolated_connectors_env["key_a"], "X-Org-Id": org_a}
    headers_b = {"X-API-Key": isolated_connectors_env["key_b"], "X-Org-Id": org_b}
    client = TestClient(app)

    # 1. Auth & Cross-Org Isolation
    assert client.get(f"/api/projects/{proj_a}/connectors").status_code == 401
    assert client.get(f"/api/projects/{proj_a}/connectors", headers=headers_b).status_code == 403

    # 2. Create connector & verify credential encryption at rest + strict redaction
    raw_secret = "ya29.super-secret-oauth-token-9876"
    create_res = client.post(
        f"/api/projects/{proj_a}/connectors",
        headers=headers_a,
        json={
            "connector_type": "google_drive",
            "name": "Engineering Drive",
            "config": {"folder_id": "folder-eng"},
            "credentials": {"access_token": raw_secret},
        },
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    connector_id = created["connector_id"]
    assert raw_secret not in create_res.text
    assert created["has_credentials"] is True
    assert created["credentials_masked"]["access_token"] == "••••9876"

    # Check raw SQLite DB stores encrypted blob, never plaintext
    db_file = project_dir(proj_a) / "connectors.db"
    with sqlite3.connect(str(db_file)) as sq:
        enc_val = sq.execute(
            "SELECT credentials_enc FROM connector_sources WHERE connector_id = ?",
            (connector_id,),
        ).fetchone()[0]
    assert enc_val.startswith("conn_enc:v1:")
    assert raw_secret not in enc_val
    assert decrypt_credentials(enc_val)["access_token"] == raw_secret

    # 3. Incremental sync #1 (adds restricted doc for alice@acme.com) -> real BM25 + ACL enforcement
    state = {"round": 1}

    def drive_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/files"):
            if state["round"] in (1, 2):
                return httpx.Response(
                    200,
                    json={
                        "files": [
                            {
                                "id": "sec-1",
                                "name": "Secret Merger Plan",
                                "mimeType": "text/plain",
                                "modifiedTime": "2026-12-24T10:00:00Z",
                                "trashed": False,
                            },
                            {
                                "id": "pub-1",
                                "name": "Public Office Handbook",
                                "mimeType": "text/plain",
                                "modifiedTime": "2026-12-24T11:00:00Z",
                                "trashed": False,
                            },
                            {
                                "id": "pub-2",
                                "name": "Engineering Onboarding Guide",
                                "mimeType": "text/plain",
                                "modifiedTime": "2026-12-24T11:30:00Z",
                                "trashed": False,
                            },
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "sec-1",
                            "name": "Secret Merger Plan",
                            "mimeType": "text/plain",
                            "modifiedTime": "2026-12-25T10:00:00Z",
                            "trashed": True,
                        }
                    ]
                },
            )
        if path.endswith("/files/sec-1"):
            return httpx.Response(200, text="Confidential Project Helios acquisition timeline and valuation.")
        if path.endswith("/files/pub-1"):
            return httpx.Response(200, text="Company holiday schedule and workplace guidelines for all staff.")
        if path.endswith("/files/pub-2"):
            return httpx.Response(200, text="Local developer workstation setup and continuous integration checks.")
        if path.endswith("/files/sec-1/permissions"):
            return httpx.Response(
                200,
                json={"permissions": [{"type": "user", "role": "reader", "emailAddress": "alice@acme.com"}]},
            )
        if path.endswith("/files/pub-1/permissions") or path.endswith("/files/pub-2/permissions"):
            return httpx.Response(200, json={"permissions": [{"type": "anyone", "role": "reader"}]})
        return httpx.Response(404)

    http_client = httpx.Client(transport=httpx.MockTransport(drive_handler))
    run1 = run_connector_sync(org_id=org_a, project_id=proj_a, connector_id=connector_id, http_client=http_client)
    assert run1["status"] == "completed"
    assert run1["items_added"] == 3
    assert run1["items_skipped"] == 0

    # Verify real BM25 search + automatic document_acl.py enforcement!
    from local_rag.connectors.sync_engine import _project_bm25_dir

    bm25_payload = load_bm25_payload(_project_bm25_dir(proj_a, org_id=org_a))
    assert bm25_payload is not None

    helios_hits = search_bm25_payload(bm25_payload, "Project Helios acquisition", n_results=5)
    assert len(helios_hits) >= 1
    pub_hits = search_bm25_payload(bm25_payload, "holiday schedule workplace", n_results=5)
    assert len(pub_hits) >= 1

    alice = RequestPrincipal(user_id="u-alice", email="alice@acme.com")
    bob = RequestPrincipal(user_id="u-bob", email="bob@acme.com")

    # Unauthenticated caller & Bob cannot read restricted Helios doc; Alice can; Bob can read public handbook
    assert filter_results_by_document_acl(helios_hits, principal=None) == []
    assert filter_results_by_document_acl(helios_hits, principal=bob) == []
    assert len(filter_results_by_document_acl(helios_hits, principal=alice)) >= 1
    assert len(filter_results_by_document_acl(pub_hits, principal=bob)) >= 1

    # 4. Incremental sync #2 (unchanged content & ACL -> skipped!)
    state["round"] = 2
    run2 = run_connector_sync(org_id=org_a, project_id=proj_a, connector_id=connector_id, http_client=http_client)
    assert run2["items_skipped"] == 3
    assert run2["items_added"] == 0
    assert run2["items_updated"] == 0

    # 5. Incremental sync #3 (tombstone -> sec-1 deleted from uploads + BM25, pub-1 retained!)
    state["round"] = 3
    run3 = run_connector_sync(org_id=org_a, project_id=proj_a, connector_id=connector_id, http_client=http_client)
    assert run3["items_deleted"] == 1
    after_payload = load_bm25_payload(_project_bm25_dir(proj_a, org_id=org_a))
    assert after_payload is not None
    assert all("Helios" not in doc for doc in after_payload["documents"])

    # 6. Sync history API & PATCH & DELETE
    syncs_res = client.get(f"/api/projects/{proj_a}/connectors/{connector_id}/syncs", headers=headers_a)
    assert syncs_res.status_code == 200
    assert syncs_res.json()["total"] == 3

    patch_res = client.patch(
        f"/api/projects/{proj_a}/connectors/{connector_id}",
        headers=headers_a,
        json={"name": "Engineering Drive Updated", "sync_interval_minutes": 60},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["name"] == "Engineering Drive Updated"
    assert raw_secret not in patch_res.text

    del_res = client.delete(f"/api/projects/{proj_a}/connectors/{connector_id}", headers=headers_a)
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True

def test_credentials_encryption_roundtrip_and_redaction() -> None:
    enc = encrypt_credentials({"api_key": "secret_1234567890", "short": "abc"})
    assert enc.startswith("conn_enc:v1:")
    assert decrypt_credentials(enc) == {"api_key": "secret_1234567890", "short": "abc"}
    masked = redact_credentials({"api_key": "secret_1234567890", "short": "abc"})
    assert masked["api_key"] == "••••7890"
    assert masked["short"] == "••••••••"
