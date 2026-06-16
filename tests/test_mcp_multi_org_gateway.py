"""MCP gateway multi-org and transport policy."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import threading
import time

import pytest

from local_rag.workspace.org import create_organization




@pytest.fixture(autouse=True)
def _bind_mcp_tool_auth():
    """Tool handlers require RBAC context when secure mode is enabled."""
    from local_rag.security.api_key_registry import (
        bind_request_api_key_org_roles,
        bind_request_api_key_scope,
    )

    bind_request_api_key_scope(frozenset({"org-a", "org-b"}))
    bind_request_api_key_org_roles({})
    yield
    bind_request_api_key_scope(None)
    bind_request_api_key_org_roles(None)


@pytest.fixture
def multi_org_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    (projects / "_workspace").mkdir(parents=True)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    create_organization(display_name="A", org_id="org-a")
    create_organization(display_name="B", org_id="org-b")
    yield


def test_stdio_transport_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_TRANSPORT", "stdio")
    from services.mcp_gateway.config import require_streamable_http_transport

    with pytest.raises(SystemExit):
        require_streamable_http_transport()


def test_org_request_scope_sets_active_org(multi_org_env, monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.org.context import get_active_org_id
    from local_rag.org.request_scope import org_request_scope

    monkeypatch.setattr(
        "local_rag.org.request_scope.ensure_org_warmed",
        lambda _oid: None,
    )
    assert get_active_org_id() is None
    with org_request_scope("org-a", warm=False) as scope:
        assert scope.org_id == "org-a"
        assert get_active_org_id() == "org-a"
    assert get_active_org_id() is None


def test_search_org_knowledge_uses_scoped_org(multi_org_env, monkeypatch: pytest.MonkeyPatch) -> None:
    from services.mcp_gateway import server

    server._startup_done.set()
    captured: list[str] = []

    def _fake_run(scope, **kwargs):
        captured.append(scope.org_id)
        return {
            "status": "ok",
            "message": "",
            "scope_node_id": scope.scope_node_id,
            "results": [
                {
                    "document": "doc",
                    "source": "a.pdf",
                    "score": 0.9,
                }
            ],
        }

    monkeypatch.setattr(server, "run_org_search", _fake_run)
    monkeypatch.setattr(
        "local_rag.org.request_scope.ensure_org_warmed",
        lambda _oid: None,
    )
    out_a = server.search_org_knowledge("org-a", "security policy")
    out_b = server.search_org_knowledge("org-b", "security policy")
    assert captured == ["org-a", "org-b"]
    assert "org-a" in out_a
    assert "org-b" in out_b
    for text in (out_a, out_b):
        assert "MCP ENFORCEMENT" in text
        assert "HUMAN APPROVAL REQUIRED" in text
        assert "Use ONLY facts" in text


def test_search_not_found_includes_tool_enforcement(
    multi_org_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    from services.mcp_gateway import server

    server._startup_done.set()
    monkeypatch.setattr(
        "local_rag.org.request_scope.ensure_org_warmed",
        lambda _oid: None,
    )
    monkeypatch.setattr(
        server,
        "run_org_search",
        lambda scope, **kwargs: {"status": "no_match", "message": "", "results": []},
    )
    out = server.search_org_knowledge("org-a", "pci compliance")
    assert "[NOT_FOUND]" in out
    assert "MCP ENFORCEMENT" in out
    assert "Information not found in knowledge base" in out


def test_search_low_confidence_includes_tool_enforcement(
    multi_org_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    from services.mcp_gateway import server

    server._startup_done.set()
    monkeypatch.setattr(
        "local_rag.org.request_scope.ensure_org_warmed",
        lambda _oid: None,
    )
    monkeypatch.setattr(
        server,
        "run_org_search",
        lambda scope, **kwargs: {
            "status": "no_match",
            "message": "",
            "metadata": {
                "confidence_threshold": 0.45,
                "confidence_margin": 0.05,
                "used_rescue": False,
            },
            "results": [{"document": "Answer: No.", "source": "matrix.xlsx", "score": 0.12}],
        },
    )
    out = server.search_org_knowledge("org-a", "generative AI")
    assert "LOW CONFIDENCE CANDIDATES" in out
    assert "MCP ENFORCEMENT" in out
    assert "Answer: No." in out


def test_search_rejects_unknown_org(multi_org_env, monkeypatch: pytest.MonkeyPatch) -> None:
    from services.mcp_gateway import server

    server._startup_done.set()
    result = server.search_org_knowledge("no-such-org", "query")
    assert "[ERROR]" in result


def test_get_org_knowledge_base_status_reports_org_collection(
    multi_org_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.index.types import KBStatus
    from services.mcp_gateway import server

    server._startup_done.set()
    monkeypatch.setattr(
        "local_rag.org.request_scope.ensure_org_warmed",
        lambda _oid: None,
    )
    monkeypatch.setattr(
        "services.mcp_gateway.server.read_org_kb_status",
        lambda org_id: KBStatus(
            ready=True,
            chunk_count=282,
            source_files=["sample.pdf"],
            embedding_model="BAAI/bge-small-en-v1.5",
            db_path=str(org_id),
            collection_name=f"{org_id.replace('-', '_')}_kb",
        ),
    )

    result = server.get_org_knowledge_base_status("org-a")

    assert "[OK] Knowledge Base is Ready" in result
    assert "Organization       : org-a" in result
    assert "Indexed chunks     : 282" in result
    assert "Collection         : org_a_kb" in result
    assert "sample.pdf" in result


def test_search_rejects_scope_node_from_other_org(multi_org_env, monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.workspace.loader import load_workspace
    from services.mcp_gateway import server

    manifest = load_workspace()
    root_b = manifest.org_root("org-b")
    assert root_b is not None
    server._startup_done.set()
    monkeypatch.setattr(
        "local_rag.org.request_scope.ensure_org_warmed",
        lambda _oid: None,
    )
    result = server.search_org_knowledge(
        "org-a",
        "policy",
        scope_node_id=root_b.id,
    )
    assert "[ERROR]" in result


def _gateway_search_patches(monkeypatch: pytest.MonkeyPatch):
    from services.mcp_gateway import server

    server._startup_done.set()
    monkeypatch.setattr(
        "local_rag.org.request_scope.ensure_org_warmed",
        lambda _oid: None,
    )
    return server


def test_concurrent_search_org_knowledge_isolation(
    multi_org_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = _gateway_search_patches(monkeypatch)
    lock = threading.Lock()
    active: list[str] = []

    def _fake_run(scope, **kwargs):
        with lock:
            active.append(scope.org_id)
        time.sleep(0.08)
        label = "from-a" if scope.org_id == "org-a" else "from-b"
        return {
            "status": "ok",
            "message": "",
            "scope_node_id": scope.scope_node_id,
            "results": [{"document": label, "source": f"{label}.pdf", "score": 0.9}],
        }

    monkeypatch.setattr(server, "run_org_search", _fake_run)

    def _call(org_id: str) -> str:
        from local_rag.security.api_key_registry import (
            bind_request_api_key_org_roles,
            bind_request_api_key_scope,
        )

        bind_request_api_key_scope(frozenset({"org-a", "org-b"}))
        bind_request_api_key_org_roles({})
        try:
            return server.search_org_knowledge(org_id, "concurrent query")
        finally:
            bind_request_api_key_scope(None)
            bind_request_api_key_org_roles(None)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(_call, "org-a"),
            pool.submit(_call, "org-b"),
            pool.submit(_call, "org-a"),
            pool.submit(_call, "org-b"),
        ]
        outputs = [f.result() for f in as_completed(futures)]

    assert active.count("org-a") >= 1
    assert active.count("org-b") >= 1
    for text in outputs:
        if "from-a" in text:
            assert "from-b" not in text
        if "from-b" in text:
            assert "from-a" not in text
