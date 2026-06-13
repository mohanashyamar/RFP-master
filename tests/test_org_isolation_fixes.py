"""Tests for org-level separation fixes (retrieval filters, scoped search, ingest queue)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from api.models import SearchRequest
from local_rag.index.filters import ORG_ID_REQUIRED_MSG, build_index_filter
from local_rag.org.isolation import OrgIsolationError
from local_rag.workspace.scoped_search import execute_scoped_search


def test_project_search_where_includes_org_id(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.services import project_search

    captured: dict[str, object] = {}

    def _fake_build_chroma_where(**kwargs):
        captured.update(kwargs)
        return {"scoped": True}

    class FakeManifest:
        project_id = "lib-a"
        index = {}

    monkeypatch.setattr(
        "local_rag.org.storage.resolve_vector_index_for_project",
        lambda _pid, _idx: {"path": "projects/_workspace/orgs/org-a/vector_db"},
    )
    monkeypatch.setattr(
        "local_rag.org.storage.require_project_org_id",
        lambda _pid: "org-a",
    )
    monkeypatch.setattr(
        "local_rag.index.chroma_filters.build_chroma_where",
        _fake_build_chroma_where,
    )
    monkeypatch.setattr(
        project_search,
        "execute_retrieval",
        lambda **_kwargs: MagicMock(status="ok", message="", results=[], metadata=MagicMock()),
    )
    monkeypatch.setattr(
        "local_rag.retrieval.http_audit.audit_retrieval_outcome",
        lambda **_kwargs: None,
    )
    monkeypatch.setattr(
        "api.services.retrieval_metadata.retrieval_metadata_payload",
        lambda _meta: {},
    )
    project_search._search_under_scope(
        FakeManifest(),
        SearchRequest(query="policy", max_results=3),
    )
    assert captured["org_id"] == "org-a"
    assert captured["project_scope"] == "lib-a"
    assert captured["require_org_id"] is True


def test_project_generate_where_includes_org_id(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.routes.generate import GenerateRequest
    from api.services.project_generate import _where_from_request_for_project

    captured: dict[str, object] = {}

    def _fake_build_chroma_where(**kwargs):
        captured.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr(
        "local_rag.org.storage.resolve_vector_index_for_project",
        lambda _pid, _idx: {"path": "projects/_workspace/orgs/org-a/vector_db"},
    )
    monkeypatch.setattr(
        "local_rag.org.storage.require_project_org_id",
        lambda _pid: "org-a",
    )
    monkeypatch.setattr(
        "api.services.project_generate.build_chroma_where",
        _fake_build_chroma_where,
    )
    req = GenerateRequest(question="q", max_results=3)
    manifest = type("M", (), {"index": {}})()
    result = _where_from_request_for_project(req, "project-a", manifest)
    assert result == {"ok": True}
    assert captured["org_id"] == "org-a"
    assert captured["project_scope"] == "project-a"
    assert captured["require_org_id"] is True


def test_build_index_filter_strict_requires_org_id() -> None:
    with pytest.raises(OrgIsolationError, match=ORG_ID_REQUIRED_MSG):
        build_index_filter(project_scope="lib-a", require_org_id=True)


def test_execute_scoped_search_isolation_error_for_unlinked_projects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.resolve_project_org_context",
        lambda _pid: (None, None),
    )
    outcome = execute_scoped_search(
        ["orphan-lib"],
        query="test",
        max_results=3,
    )
    assert outcome.status == "isolation_error"
    assert "organization" in outcome.message.lower()


def test_is_org_active_false_when_registry_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.db import organization_store

    monkeypatch.setattr(organization_store, "get_organization", lambda _oid: None)
    registry = MagicMock()
    registry.is_org_stopped.return_value = True
    monkeypatch.setattr("local_rag.org_registry.get_org_registry", lambda: registry)
    assert organization_store.is_org_active("org-a") is False


def test_rebuild_bm25_from_collection_requires_db_path(tmp_path: Path) -> None:
    from local_rag.index.bm25_store import rebuild_bm25_from_collection

    collection = MagicMock()
    collection.get.return_value = {"ids": [], "documents": [], "metadatas": []}
    rebuild_bm25_from_collection(collection, db_path=tmp_path)


def test_project_index_block_marks_org_scoped() -> None:
    from local_rag.org.storage import project_index_block

    block = project_index_block("org-a", "lib-a")
    assert block["org_scoped"] is True


def test_require_ingest_mutation_gates_blocks_incomplete_structure() -> None:
    from api.deps.ingest_guards import require_ingest_mutation_gates

    with patch(
        "api.deps.structure_completeness.org_structure_incomplete_message",
        return_value="structure incomplete",
    ):
        with pytest.raises(HTTPException) as exc:
            require_ingest_mutation_gates("lib-a", "org-a")
    assert exc.value.status_code == 400
    assert "structure incomplete" in str(exc.value.detail)
