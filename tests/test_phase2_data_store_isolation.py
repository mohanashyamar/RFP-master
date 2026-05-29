from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.ingest.build_db_flow import prepare_ingest_org_context
from local_rag.index.operations import list_metadata_values, reset_store_binding_for_path
from local_rag.vectorstore import cache as cache_mod
from local_rag.vectorstore.chroma_binding import VectorStoreManager
from local_rag.vectorstore.chroma_load import open_or_create_collection


def test_prepare_ingest_org_context_requires_org_when_not_in_bench(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTD_BENCH_INGEST", "1")
    with patch("local_rag.bench.context.is_bench_runtime", return_value=False), patch(
        "local_rag.ingest.build_db_flow.resolve_ingest_project_id",
        return_value="proj-a",
    ), patch(
        "local_rag.org.isolation.require_org_for_ingest",
        return_value="org-a",
    ) as require_org_mock, patch(
        "local_rag.org.context.get_active_org_id",
        return_value=None,
    ), patch("local_rag.org.context.set_active_org_id") as set_org_mock:
        prepare_ingest_org_context(ctx=object())
    require_org_mock.assert_called_once_with("proj-a")
    set_org_mock.assert_called_once_with("org-a")


def test_prepare_ingest_org_context_skips_only_bench_runtime() -> None:
    with patch("local_rag.bench.context.is_bench_runtime", return_value=True), patch(
        "local_rag.org.isolation.require_org_for_ingest",
    ) as require_org_mock:
        prepare_ingest_org_context(ctx=object())
    require_org_mock.assert_not_called()


def test_list_metadata_values_uses_manager_binding() -> None:
    manager = MagicMock()
    manager.is_ready.return_value = True
    manager.list_metadata_values.return_value = ["one", "two"]
    with patch("local_rag.index.operations.get_db", return_value=manager):
        values = list_metadata_values("doc_type", limit=10)
    assert values == ["one", "two"]
    manager.list_metadata_values.assert_called_once_with("doc_type", limit=10)


def test_vectorstore_load_uses_selected_model_over_module_global() -> None:
    manager = VectorStoreManager()
    fake_collection = MagicMock()
    fake_collection.count.return_value = 0
    with patch("local_rag.vectorstore.chroma_binding.get_selected_embedding_model", return_value="model-selected"), patch(
        "local_rag.embeddings.registry.effective_embedding_model",
        return_value="model-selected",
    ), patch(
        "sentence_transformers.SentenceTransformer",
        return_value=MagicMock(),
    ), patch(
        "local_rag.vectorstore.chroma_binding._resolve_local_embedding_family",
        return_value="bge",
    ), patch(
        "local_rag.vectorstore.chroma_binding.load_embedding_functions",
        return_value=(MagicMock(), MagicMock()),
    ) as load_embed_mock, patch(
        "chromadb.PersistentClient",
        return_value=MagicMock(),
    ), patch(
        "local_rag.vectorstore.chroma_binding.open_or_create_collection",
        return_value=fake_collection,
    ), patch(
        "local_rag.vectorstore.chroma_binding.validate_stored_dimensions",
        return_value=None,
    ), patch(
        "local_rag.vectorstore.chroma_binding.load_bm25_payload",
        return_value={},
    ), patch(
        "local_rag.vectorstore.chroma_binding.list_source_files",
        return_value=[],
    ):
        ok = manager._load_unlocked()
    assert ok is True
    assert load_embed_mock.call_args.kwargs["embedding_model"] == "model-selected"


def test_open_or_create_collection_skips_legacy_on_org_mismatch() -> None:
    client = MagicMock()
    canonical = "org_deadbeef_kb"
    legacy_bad = "org_a_kb"
    legacy_good = "org_a_2_kb"
    good_collection = MagicMock()
    with patch("local_rag.vectorstore.chroma_load.config.active_collection_name", return_value=canonical), patch(
        "local_rag.org.storage.active_collection_name_candidates",
        return_value=[canonical, legacy_bad, legacy_good],
    ), patch(
        "local_rag.vectorstore.chroma_load.open_existing_collection",
        side_effect=[
            __import__("chromadb").errors.NotFoundError("missing"),
            MagicMock(),
            good_collection,
        ],
    ), patch(
        "local_rag.vectorstore.chroma_load._legacy_collection_owned_by_active_org",
        side_effect=[False, True],
    ):
        collection = open_or_create_collection(client, MagicMock())
    assert collection is good_collection


def test_manager_cache_max_is_clamped() -> None:
    with patch("local_rag.vectorstore.cache.runtime_str", return_value="1000"):
        assert cache_mod._resolved_manager_cache_max() == 64
    with patch("local_rag.vectorstore.cache.runtime_str", return_value="0"):
        assert cache_mod._resolved_manager_cache_max() == 1
    with patch("local_rag.vectorstore.cache.runtime_str", return_value="abc"):
        assert cache_mod._resolved_manager_cache_max() == 3


def test_reset_store_binding_for_path_uses_runtime_config() -> None:
    manager = MagicMock()
    cfg = MagicMock()
    cfg.active_vector_db_path.return_value = Path("d:/Workspace/RFP-master/vector_db")
    cfg.active_collection_name.return_value = "smartd_kb"
    active_path = str(cfg.active_vector_db_path.return_value.resolve())
    with patch("local_rag.runtime_config.access.active_rag_config", return_value=cfg), patch(
        "local_rag.index.operations.get_db",
        return_value=manager,
    ):
        reset_store_binding_for_path(active_path, "smartd_kb")
    manager.reset_binding.assert_called_once()
