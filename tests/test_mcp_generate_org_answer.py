"""MCP generate_org_answer tool."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from local_rag.workspace.org import create_organization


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
    yield


def test_generate_org_answer_returns_answer(multi_org_env, monkeypatch: pytest.MonkeyPatch) -> None:
    from services.mcp_gateway import server

    server._startup_done.set()
    monkeypatch.setattr(
        "local_rag.org.request_scope.ensure_org_warmed",
        lambda _oid: None,
    )

    def _fake_run(coro):
        coro.close()
        return {
            "status": "ok",
            "message": "",
            "answer": "We encrypt data at rest.",
            "sources": ["security.pdf"],
            "org_id": "org-a",
            "scope_node_id": "node-1",
        }

    with patch("services.mcp_gateway.server.run_coroutine_sync", side_effect=_fake_run):
        out = server.generate_org_answer("org-a", "How is data protected?")
    assert "encrypt" in out.lower()
    assert "org-a" in out


def test_generate_org_answer_rejects_cross_org_key(
    multi_org_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    from local_rag.security.api_key_registry import bind_request_api_key_scope
    from services.mcp_gateway import server

    server._startup_done.set()
    bind_request_api_key_scope(frozenset({"org-b"}))
    try:
        out = server.generate_org_answer("org-a", "question")
        assert "[ERROR]" in out
    finally:
        bind_request_api_key_scope(None)
