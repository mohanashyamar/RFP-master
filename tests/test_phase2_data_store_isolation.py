from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.ingest.org_context import prepare_ingest_org_context
from local_rag.index.operations import list_metadata_values, reset_store_binding_for_path
from local_rag.vectorstore import cache as cache_mod
from local_rag.vectorstore.chroma_binding import VectorStoreManager
from local_rag.vectorstore.chroma_load import open_or_create_collection


def test_prepare_ingest_org_context_sets_org_for_project(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTD_BENCH_INGEST", "1")
    with patch(
        "local_rag.ingest.org_context.resolve_ingest_project_id",
        return_value="proj-a",
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.require_project_org_id",
        return_value="org-a",
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.get_active_org_id",
        return_value="org-stale",
        autospec=True,
    ), patch("local_rag.ingest.org_context.set_active_org_id", autospec=True) as set_org_mock:
        from local_rag.org.isolation import OrgIsolationError

        with pytest.raises(OrgIsolationError):
            prepare_ingest_org_context(ctx=object())
        set_org_mock.assert_not_called()


def test_prepare_ingest_org_context_sets_org_when_active_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTD_BENCH_INGEST", "1")
    with patch(
        "local_rag.ingest.org_context.resolve_ingest_project_id",
        return_value="proj-a",
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.require_project_org_id",
        return_value="org-a",
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.get_active_org_id",
        return_value="org-a",
        autospec=True,
    ), patch("local_rag.ingest.org_context.set_active_org_id", autospec=True) as set_org_mock:
        prepare_ingest_org_context(ctx=object())
    set_org_mock.assert_called_once_with("org-a")


def test_list_metadata_values_uses_manager_binding() -> None:
    manager = MagicMock()
    manager.is_ready.return_value = True
    manager.list_metadata_values.return_value = ["one", "two"]
    with patch("local_rag.index.operations.get_db", return_value=manager, autospec=True):
        values = list_metadata_values("doc_type", limit=10)
    assert values == ["one", "two"]
    manager.list_metadata_values.assert_called_once_with("doc_type", limit=10)


def test_vectorstore_load_uses_selected_model_over_module_global(tmp_path: Path) -> None:
    manager = VectorStoreManager()
    fake_collection = MagicMock()
    fake_collection.count.return_value = 0
    vdb = tmp_path / "vector_db"
    bm25 = tmp_path / "bm25"
    vdb.mkdir()
    bm25.mkdir()
    with patch(
        "local_rag.vectorstore.chroma_binding.get_selected_embedding_model",
        return_value="model-selected",
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.config.active_vector_db_path",
        return_value=vdb,
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.config.active_bm25_path",
        return_value=bm25,
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.config.active_tenant",
        return_value="",
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.config.active_database",
        return_value="",
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.config.active_collection_name",
        return_value="kb",
        autospec=True,
    ), patch(
        "local_rag.models.routing.resolve_embedding_server_url",
        return_value="http://embeddings.test",
        autospec=True,
    ), patch(
        "local_rag.models.routing.embedding_inference_configured",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.providers.factory.build_embedding_provider_for_model",
        return_value=MagicMock(),
        autospec=True,
    ), patch(
        "local_rag.providers.embedding.http_inference.HttpEmbeddingProvider",
        return_value=MagicMock(),
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.load_provider_embedding_functions",
        return_value=(MagicMock(), MagicMock()),
        autospec=True,
    ) as load_embed_mock, patch(
        "local_rag.vectorstore.chroma_client.create_chroma_client",
        return_value=MagicMock(),
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.open_or_create_collection",
        return_value=fake_collection,
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.validate_stored_dimensions",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.index.bm25_store_backend.resolve_bm25_store",
        autospec=True,
    ) as resolve_bm25_mock, patch(
        "local_rag.vectorstore.chroma_binding.list_source_files",
        return_value=[],
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.mark_kb_revision_synced",
        autospec=True,
    ):
        resolve_bm25_mock.return_value.load_payload.return_value = {}
        ok = manager._load_unlocked()
    assert ok is True
    assert load_embed_mock.call_args.kwargs["embedding_model"] == "model-selected"


def test_open_or_create_collection_creates_when_missing() -> None:
    client = MagicMock()
    new_collection = MagicMock()
    with patch(
        "local_rag.vectorstore.chroma_load.config.active_collection_name",
        return_value="contracts_kb",
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_load.open_existing_collection",
        side_effect=__import__("chromadb").errors.NotFoundError("missing"),
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_load.create_collection_or_open",
        return_value=new_collection,
        autospec=True,
    ) as create_mock:
        collection = open_or_create_collection(client, MagicMock())
    assert collection is new_collection
    create_mock.assert_called_once()


def test_manager_cache_max_is_clamped() -> None:
    with patch("local_rag.vectorstore.cache.runtime_str", return_value="1000", autospec=True):
        assert cache_mod._resolved_manager_cache_max() == 64
    with patch("local_rag.vectorstore.cache.runtime_str", return_value="0", autospec=True):
        assert cache_mod._resolved_manager_cache_max() == 1
    with patch("local_rag.vectorstore.cache.runtime_str", return_value="abc", autospec=True):
        assert cache_mod._resolved_manager_cache_max() == 3


def test_reset_store_binding_for_path_uses_runtime_config() -> None:
    manager = MagicMock()
    cfg = MagicMock()
    cfg.active_vector_db_path.return_value = Path("d:/Workspace/RFP-master/vector_db")
    cfg.active_collection_name.return_value = "smartd_kb"
    active_path = str(cfg.active_vector_db_path.return_value.resolve())
    with patch("local_rag.runtime_config.access.active_rag_config", return_value=cfg, autospec=True), patch(
        "local_rag.index.operations.get_db",
        return_value=manager,
        autospec=True,
    ):
        reset_store_binding_for_path(active_path, "smartd_kb")
    manager.reset_binding.assert_called_once()
