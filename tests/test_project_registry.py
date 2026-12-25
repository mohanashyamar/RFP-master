"""Unit tests for ProjectRegistry and project runtime scope."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from local_rag.project_registry import ProjectRegistry
from local_rag.runtime_config.snapshot import RuntimeSnapshot


def test_start_project_preloads_and_registers() -> None:
    registry = ProjectRegistry()
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "demo", "index": {}}
    snap = RuntimeSnapshot.from_values({
        "VECTOR_DB_PATH": "projects/demo/vector_db",
        "COLLECTION_NAME": "demo_kb",
        "EMBEDDING_MODEL": "test-embed",
    })
    rag_ctx = MagicMock()
    with patch("local_rag.project_registry.load_manifest", return_value=manifest, autospec=True), patch(
        "local_rag.project_registry.RuntimeSnapshot.from_manifest",
        return_value=snap,
        autospec=True,
    ), patch("local_rag.project_registry.project_runtime_scope", autospec=True) as mock_scope, patch(
        "local_rag.project_registry.vectorstore.load",
        autospec=True,
    ), patch(
        "local_rag.project_registry.vectorstore.is_ready",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.project_registry.RAGContext.for_snapshot",
        return_value=rag_ctx,
        autospec=True,
    ):
        mock_scope.return_value.__enter__ = lambda s: snap
        mock_scope.return_value.__exit__ = lambda s, *a: None
        assert registry.start("demo") is True
    assert registry.is_running("demo")
    assert registry.list_running() == ["demo"]


def test_start_already_running_returns_false() -> None:
    registry = ProjectRegistry()
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "demo"}
    with patch("local_rag.project_registry.load_manifest", return_value=manifest, autospec=True), patch(
        "local_rag.project_registry.RuntimeSnapshot.from_manifest",
        return_value=RuntimeSnapshot.from_values({"COLLECTION_NAME": "demo_kb"}),
        autospec=True,
    ), patch("local_rag.project_registry.project_runtime_scope", autospec=True), patch(
        "local_rag.project_registry.vectorstore.load",
        autospec=True,
    ), patch(
        "local_rag.project_registry.vectorstore.is_ready",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.project_registry.RAGContext.for_snapshot",
        return_value=MagicMock(),
        autospec=True,
    ):
        assert registry.start("demo") is True
        assert registry.start("demo") is False


def test_stop_evicts_cache_without_reset_index_backend() -> None:
    registry = ProjectRegistry()
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "demo"}
    snap = RuntimeSnapshot.from_values({
        "VECTOR_DB_PATH": "p/demo/vector_db",
        "COLLECTION_NAME": "demo_kb",
        "EMBEDDING_MODEL": "e1",
    })
    with patch("local_rag.project_registry.load_manifest", return_value=manifest, autospec=True), patch(
        "local_rag.project_registry.RuntimeSnapshot.from_manifest",
        return_value=snap,
        autospec=True,
    ), patch("local_rag.project_registry.project_runtime_scope", autospec=True), patch(
        "local_rag.project_registry.vectorstore.load",
        autospec=True,
    ), patch(
        "local_rag.project_registry.vectorstore.is_ready",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.project_registry.RAGContext.for_snapshot",
        return_value=MagicMock(),
        autospec=True,
    ), patch(
        "local_rag.project_registry.evict_snapshot_key",
        autospec=True,
    ) as mock_evict, patch(
        "local_rag.index.registry.reset_index_backend",
        autospec=True,
    ) as mock_reset:
        registry.start("demo")
        assert registry.stop("demo") is True
        mock_evict.assert_called_once_with(snap)
        mock_reset.assert_not_called()
    assert not registry.is_running("demo")


def test_stop_not_running_returns_false() -> None:
    registry = ProjectRegistry()
    assert registry.stop("missing") is False


def test_shutdown_all_clears_registry() -> None:
    registry = ProjectRegistry()
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "a"}
    with patch("local_rag.project_registry.load_manifest", return_value=manifest, autospec=True), patch(
        "local_rag.project_registry.RuntimeSnapshot.from_manifest",
        return_value=RuntimeSnapshot.from_values({"COLLECTION_NAME": "a_kb"}),
        autospec=True,
    ), patch("local_rag.project_registry.project_runtime_scope", autospec=True), patch(
        "local_rag.project_registry.vectorstore.load",
        autospec=True,
    ), patch(
        "local_rag.project_registry.vectorstore.is_ready",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.project_registry.RAGContext.for_snapshot",
        return_value=MagicMock(),
        autospec=True,
    ), patch("local_rag.project_registry.evict_snapshot_key", autospec=True):
        registry.start("a")
        registry.shutdown_all()
    assert registry.list_running() == []


def test_start_missing_manifest_raises() -> None:
    registry = ProjectRegistry()
    with patch("local_rag.project_registry.load_manifest", return_value=None, autospec=True):
        with pytest.raises(KeyError):
            registry.start("nope")
