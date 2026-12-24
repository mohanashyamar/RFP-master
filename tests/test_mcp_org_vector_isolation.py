"""MCP and scoped search enforce per-organization isolation."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.index.chroma_filters import build_chroma_where
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.workspace.org import create_organization


@pytest.fixture
def dual_org_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import new_project_manifest
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path
    from local_rag.workspace.operations import add_node
    from local_rag.workspace.schema import NODE_COLLECTION

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    save_manifest(new_project_manifest("lib-a", display_name="Lib A"))
    save_manifest(new_project_manifest("lib-b", display_name="Lib B"))
    _, _, root_a = create_organization(display_name="Org A", org_id="org-a")
    create_organization(display_name="Org B", org_id="org-b")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Lib A",
        parent_id=root_a.id,
        project_id="lib-a",
    )
    manifest = __import__("local_rag.workspace.loader", fromlist=["load_workspace"]).load_workspace()
    root_b = manifest.org_root("org-b")
    assert root_b is not None
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Lib B",
        parent_id=root_b.id,
        project_id="lib-b",
    )
    yield


def test_build_chroma_where_includes_org_id() -> None:
    clause = build_chroma_where(org_id="org-a", project_scope=["lib-a"])
    assert clause is not None
    assert "org_id" in str(clause)


def test_mcp_search_where_clause_is_org_scoped(dual_org_env, monkeypatch: pytest.MonkeyPatch) -> None:
    from services.mcp_gateway import server

    from local_rag.security.api_key_registry import bind_request_api_key_org_roles, bind_request_api_key_scope

    bind_request_api_key_scope(frozenset({"org-a", "org-b"}))
    bind_request_api_key_org_roles({"org-a": "member", "org-b": "member"})
    server._startup_done.set()
    captured: list[dict | None] = []

    def _fake_run(scope, **kwargs):
        captured.append(kwargs.get("where"))
        return {
            "status": "ok",
            "message": "",
            "scope_node_id": scope.scope_node_id,
            "results": [
                {
                    "document": f"secret-from-{scope.org_id}",
                    "source": f"{scope.org_id}.txt",
                    "score": 0.9,
                }
            ],
        }

    monkeypatch.setattr(server, "run_org_search", _fake_run)
    monkeypatch.setattr(
        "local_rag.org.request_scope.ensure_org_warmed",
        lambda _oid: None,
    )
    out_a = server.search_org_knowledge("org-a", "policy")
    out_b = server.search_org_knowledge("org-b", "policy")
    assert len(captured) == 2
    for where in captured:
        assert where is not None
        assert "org_id" in str(where)
    assert "secret-from-org-a" in out_a
    assert "secret-from-org-b" in out_b
    assert "secret-from-org-b" not in out_a
    assert "secret-from-org-a" not in out_b


def test_execute_scoped_search_runs_per_project_collection(
    dual_org_env, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.workspace.scoped_search import execute_scoped_search

    retrieval_calls: list[str] = []
    meta = RetrievalMetadata(
        variant_count=0,
        variant_failures=0,
        candidate_count=0,
        rerank_count=0,
        source_count=0,
        retrieval_ms=0.0,
        rerank_ms=0.0,
        total_ms=0.0,
        top_score=0.0,
        used_rescue=False,
    )
    registry = MagicMock()
    registry.is_org_stopped.return_value = False

    def _fake_retrieval(*, query, max_results, where, ctx):
        retrieval_calls.append(query)
        return RetrievalOutcome(status="ok", message="", results=[], metadata=meta)

    monkeypatch.setattr("local_rag.org_registry.get_org_registry", lambda: registry)
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.execute_retrieval",
        _fake_retrieval,
    )
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.vectorstore.load",
        lambda: True,
    )
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.vectorstore.is_ready",
        lambda: True,
    )
    ready = MagicMock(chunk_count=1)
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.vectorstore.status",
        lambda: ready,
    )
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "lib-a", "index": {}}
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.load_manifest",
        lambda _pid: manifest,
    )
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.RuntimeSnapshot.from_manifest",
        lambda _m: MagicMock(),
    )
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.request_manifest_context",
        lambda _m: MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
    )
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.runtime_snapshot_context",
        lambda _s: MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
    )
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.vectorstore.sync_vectorstore_if_kb_rebuilt_externally",
        lambda: None,
    )
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.RAGContext.for_snapshot",
        lambda *_a, **_k: MagicMock(manifest={"project_id": "lib-a"}),
    )
    monkeypatch.setattr(
        "local_rag.retrieval.http_audit.audit_retrieval_outcome",
        lambda **_kwargs: None,
    )
    monkeypatch.setattr(
        "local_rag.workspace.access.filter_projects_with_read_access",
        lambda project_ids, **_: list(project_ids),
    )

    def _stub_search_one(project_id: str, **_kwargs):
        retrieval_calls.append(_kwargs.get("query", ""))
        return project_id, [], "no_match"

    monkeypatch.setattr(
        "local_rag.workspace.scoped_search._search_one_project",
        _stub_search_one,
    )
    outcome = execute_scoped_search(
        ["lib-a"],
        query="test",
        max_results=3,
    )
    assert outcome.status == "no_match"
    assert retrieval_calls == ["test"]
