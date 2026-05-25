"""Scoped search preloads vectorstore on main thread (H-09)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.workspace import scoped_search


def test_preload_calls_vectorstore_load_once_per_project() -> None:
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "a"}
    snapshot = MagicMock()
    load_calls: list[str] = []

    def fake_load() -> None:
        load_calls.append("load")

    with (
        patch(
            "local_rag.workspace.scoped_search.load_manifest",
            side_effect=lambda pid: manifest if pid in ("a", "b") else None,
        ),
        patch(
            "local_rag.workspace.scoped_search.RuntimeSnapshot.from_manifest",
            return_value=snapshot,
        ),
        patch(
            "local_rag.workspace.scoped_search.RAGContext.for_snapshot",
            return_value=MagicMock(),
        ),
        patch("local_rag.workspace.scoped_search.vectorstore.load", side_effect=fake_load),
        patch("local_rag.workspace.scoped_search.vectorstore.is_ready", return_value=True),
        patch(
            "local_rag.workspace.scoped_search.request_manifest_context",
            return_value=MagicMock(
                __enter__=MagicMock(return_value=None),
                __exit__=MagicMock(return_value=False),
            ),
        ),
        patch(
            "local_rag.workspace.scoped_search.runtime_snapshot_context",
            return_value=MagicMock(
                __enter__=MagicMock(return_value=None),
                __exit__=MagicMock(return_value=False),
            ),
        ),
    ):
        contexts = scoped_search._preload_scoped_contexts(["a", "b"])
    assert len(load_calls) == 2
    assert contexts["a"] is not None and contexts["a"].vs_ready is True
    assert contexts["b"] is not None and contexts["b"].vs_ready is True


def test_search_worker_does_not_call_vectorstore_load() -> None:
    scoped = scoped_search._ScopedProjectContext(
        project_id="p1",
        manifest=MagicMock(),
        snapshot=MagicMock(),
        rag_ctx=MagicMock(),
        vs_ready=True,
    )
    empty_outcome = MagicMock(status="ok", results=[])

    with (
        patch("local_rag.workspace.scoped_search.vectorstore.load") as mock_load,
        patch(
            "local_rag.workspace.scoped_search.request_manifest_context",
            return_value=MagicMock(
                __enter__=MagicMock(return_value=None),
                __exit__=MagicMock(return_value=False),
            ),
        ),
        patch(
            "local_rag.workspace.scoped_search.runtime_snapshot_context",
            return_value=MagicMock(
                __enter__=MagicMock(return_value=None),
                __exit__=MagicMock(return_value=False),
            ),
        ),
        patch(
            "local_rag.workspace.scoped_search.execute_retrieval",
            return_value=empty_outcome,
        ),
    ):
        scoped_search._search_one_project(scoped, "p1", "q", 3, None)
    mock_load.assert_not_called()
