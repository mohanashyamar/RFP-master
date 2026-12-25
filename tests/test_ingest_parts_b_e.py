"""Parts B–E: BM25 policy, cancel, connectors, load-time dimension, parser contract."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.ingest.bm25_rebuild import rebuild_bm25_after_ingest
from local_rag.ingest.build_db_run import run_staged_file_ingest
from local_rag.ingest.cancel import IngestCancelToken, CANCELLED_ERROR
from local_rag.ingest.connectors.base import IngestConnector
from local_rag.ingest.connectors.local_folder import LocalFolderConnector
from local_rag.ingest.errors import IngestCancelled
from local_rag.ingest.build_db import build_database
from local_rag.plugins.errors import PluginContractViolation


def test_rebuild_bm25_after_ingest_incremental_when_small_delta(tmp_path: Path) -> None:
    collection = MagicMock()
    cfg = MagicMock()
    cfg.ingest.full_bm25_rebuild = False
    cfg.ingest.bm25_incremental_max_delta = 100
    with patch("local_rag.ingest.bm25_rebuild.active_rag_config", return_value=cfg, autospec=True), patch(
        "local_rag.ingest.bm25_rebuild.try_incremental_bm25_update",
        return_value=True,
        autospec=True,
    ) as incremental, patch(
        "local_rag.index.bm25_store.rebuild_bm25_from_collection",
        autospec=True,
    ) as full:
        ready, ms = rebuild_bm25_after_ingest(
            collection,
            clean_first=False,
            added_chunk_ids=["c1"],
            deleted_chunk_ids=[],
            db_path=tmp_path,
        )
    assert ready is True
    assert ms >= 0
    incremental.assert_called_once()
    full.assert_not_called()


def test_rebuild_bm25_after_ingest_full_on_clean_first(tmp_path: Path) -> None:
    collection = MagicMock()
    cfg = MagicMock()
    cfg.ingest.full_bm25_rebuild = False
    cfg.ingest.bm25_incremental_max_delta = 100
    with patch("local_rag.ingest.bm25_rebuild.active_rag_config", return_value=cfg, autospec=True), patch(
        "local_rag.ingest.bm25_rebuild.try_incremental_bm25_update",
        autospec=True,
    ) as incremental, patch(
        "local_rag.index.bm25_store.rebuild_bm25_from_collection",
        autospec=True,
    ) as full:
        rebuild_bm25_after_ingest(
            collection,
            clean_first=True,
            added_chunk_ids=["c1"],
            deleted_chunk_ids=[],
            db_path=tmp_path,
        )
    incremental.assert_not_called()
    full.assert_called_once()


def test_cancel_token_stops_between_files(tmp_path: Path) -> None:
    from local_rag.org.context import reset_active_org_id, set_active_org_id

    files = []
    for idx in range(3):
        path = tmp_path / f"f{idx}.txt"
        path.write_text(f"content {idx}", encoding="utf-8")
        files.append(path)
    token = IngestCancelToken()
    collection = MagicMock()
    collection.get.return_value = {"ids": [], "metadatas": []}
    completed = {"n": 0}

    def fake_ingest(*_args, **_kwargs) -> None:
        completed["n"] += 1
        if completed["n"] >= 1:
            token.request_cancel()

    cfg = MagicMock()
    cfg.ingest.parse_workers = 1
    org_token = set_active_org_id("test-org")
    try:
        with patch("local_rag.runtime_config.access.active_rag_config", return_value=cfg, autospec=True), patch(
            "local_rag.ingest.build_db_run._ingest_single_file",
            side_effect=fake_ingest,
            autospec=True,
        ), patch(
            "local_rag.ingest.chunk_meta.scope_fields_for_active_project",
            return_value={"org_id": "test-org", "project_id": "demo"},
            autospec=True,
        ), patch(
            "local_rag.ingest.org_context.require_active_ingest_org_id",
            return_value="test-org",
            autospec=True,
        ):
            with pytest.raises(IngestCancelled):
                run_staged_file_ingest(
                    files,
                    collection,
                    MagicMock(),
                    ingested_at="2026-01-01T00:00:00Z",
                    cancel_token=token,
                )
    finally:
        reset_active_org_id(org_token)


def test_build_database_cancel_emits_progress_and_revision(tmp_path: Path) -> None:
    doc = tmp_path / "a.txt"
    doc.write_text("hello", encoding="utf-8")
    resolved = str(doc.resolve())
    collection = MagicMock()
    collection.count.return_value = 1
    progress_phases: list[str] = []
    from local_rag.ingest.build_db_run import IngestRunStats

    partial_stats = IngestRunStats()
    partial_stats.added = 2
    partial_stats.deleted = 1
    with patch(
        "local_rag.ingest.build_db.collect_source_files_with_skips",
        return_value=([resolved], []),
        autospec=True,
    ), patch(
        "local_rag.models.routing.validate_embedding_route_for_ingest",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.ingest.chroma_persist.open_chroma_collection",
        return_value=(collection, None),
        autospec=True,
    ), patch(
        "local_rag.index.embedding_functions.ProviderBackedEmbeddingFunction",
        return_value=MagicMock(),
        autospec=True,
    ), patch(
        "local_rag.providers.factory.build_embedding_provider_for_model",
        return_value=MagicMock(),
        autospec=True,
    ), patch("local_rag.runtime_config.access.active_rag_config", autospec=True) as cfg_mock, patch(
        "local_rag.ingest.build_db_flow.run_staged_file_ingest",
        side_effect=IngestCancelled(CANCELLED_ERROR),
        autospec=True,
    ), patch(
        "local_rag.ingest.build_db_flow._run_bm25_rebuild",
        return_value=(True, 1.0),
        autospec=True,
    ), patch(
        "local_rag.ingest.build_db_flow.IngestRunStats",
        return_value=partial_stats,
        autospec=True,
    ), patch(
        "local_rag.ingest.build_db_flow.bump_kb_revision_marker",
        autospec=True,
    ) as bump_mock, patch("local_rag.ingest.build_db.log_ingest_banner", autospec=True), patch(
        "local_rag.ingest.build_db.resolve_ingest_project_id",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.resolve_ingest_project_id",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.require_org_for_ingest",
        return_value="test-org",
        autospec=True,
    ):
        cfg = cfg_mock.return_value
        cfg.active_vector_db_path.return_value = tmp_path
        cfg.models.embedding_model = "test-model"
        from local_rag.ingest.build_db import build_database
        result = build_database(
            [resolved],
            on_progress=lambda phase, _c, _t: progress_phases.append(phase),
        )
    assert result.cancelled is True
    assert "cancelled" in progress_phases
    bump_mock.assert_called_once()


def test_build_database_cancelled_rebuilds_bm25(tmp_path: Path) -> None:
    doc = tmp_path / "a.txt"
    doc.write_text("hello", encoding="utf-8")
    resolved = str(doc.resolve())
    collection = MagicMock()
    collection.count.return_value = 0
    bm25_mock = MagicMock(return_value=(True, 1.0))
    with patch(
        "local_rag.ingest.build_db.collect_source_files_with_skips",
        return_value=([resolved], []),
        autospec=True,
    ), patch(
        "local_rag.models.routing.validate_embedding_route_for_ingest",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.ingest.chroma_persist.open_chroma_collection",
        return_value=(collection, None),
        autospec=True,
    ), patch(
        "local_rag.index.embedding_functions.ProviderBackedEmbeddingFunction",
        return_value=MagicMock(),
        autospec=True,
    ), patch(
        "local_rag.providers.factory.build_embedding_provider_for_model",
        return_value=MagicMock(),
        autospec=True,
    ), patch("local_rag.runtime_config.access.active_rag_config", autospec=True) as cfg_mock, patch(
        "local_rag.ingest.build_db_flow.run_staged_file_ingest",
        side_effect=IngestCancelled(CANCELLED_ERROR),
        autospec=True,
    ), patch(
        "local_rag.ingest.build_db_flow._run_bm25_rebuild",
        bm25_mock,
    ), patch("local_rag.ingest.build_db.log_ingest_banner", autospec=True), patch(
        "local_rag.ingest.build_db.resolve_ingest_project_id",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.resolve_ingest_project_id",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.require_org_for_ingest",
        return_value="test-org",
        autospec=True,
    ):
        cfg = cfg_mock.return_value
        cfg.active_vector_db_path.return_value = tmp_path
        cfg.models.embedding_model = "test-model"
        from local_rag.ingest.build_db import build_database
        result = build_database([resolved])
    assert result.cancelled is True
    assert result.bm25_ready is True
    assert result.index_consistent is True
    bm25_mock.assert_called_once()


def test_build_database_returns_cancelled_result(tmp_path: Path) -> None:
    doc = tmp_path / "a.txt"
    doc.write_text("hello", encoding="utf-8")
    resolved = str(doc.resolve())
    collection = MagicMock()
    collection.count.return_value = 0
    with patch(
        "local_rag.ingest.build_db.collect_source_files_with_skips",
        return_value=([resolved], []),
        autospec=True,
    ), patch(
        "local_rag.models.routing.validate_embedding_route_for_ingest",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.ingest.chroma_persist.open_chroma_collection",
        return_value=(collection, None),
        autospec=True,
    ), patch(
        "local_rag.index.embedding_functions.ProviderBackedEmbeddingFunction",
        return_value=MagicMock(),
        autospec=True,
    ), patch(
        "local_rag.providers.factory.build_embedding_provider_for_model",
        return_value=MagicMock(),
        autospec=True,
    ), patch("local_rag.runtime_config.access.active_rag_config", autospec=True) as cfg_mock, patch(
        "local_rag.ingest.build_db_flow.run_staged_file_ingest",
        side_effect=IngestCancelled(CANCELLED_ERROR),
        autospec=True,
    ), patch("local_rag.ingest.build_db.log_ingest_banner", autospec=True), patch(
        "local_rag.ingest.build_db.resolve_ingest_project_id",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.resolve_ingest_project_id",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.require_org_for_ingest",
        return_value="test-org",
        autospec=True,
    ):
        cfg = cfg_mock.return_value
        cfg.active_vector_db_path.return_value = tmp_path
        cfg.models.embedding_model = "test-model"
        cfg.ingest.chunk_size_tokens = 512
        cfg.ingest.chunk_overlap_tokens = 64
        from local_rag.ingest.build_db import build_database
        result = build_database([resolved])
    assert result.cancelled is True
    assert result.bm25_ready is True
    assert result.index_consistent is True
    assert CANCELLED_ERROR in result.errors


def test_local_folder_connector_implements_protocol() -> None:
    assert issubclass(LocalFolderConnector, IngestConnector)


def test_local_folder_staging_preserves_paths(tmp_path: Path) -> None:
    source = tmp_path / "src"
    staging = tmp_path / "stage"
    source.mkdir(parents=True)
    (source / "x").mkdir()
    (source / "x" / "doc.txt").write_text("1", encoding="utf-8")
    staged, roots = LocalFolderConnector().stage_files(source, staging)
    assert len(staged) == 1
    assert roots == [staging.resolve()]


def test_parse_via_registry_rejects_bad_parser_return(tmp_path: Path) -> None:
    from local_rag.ingest.parsers import dispatch

    filepath = tmp_path / "f.txt"
    filepath.write_text("x", encoding="utf-8")

    class BadChunk:
        text = 123
        metadata = {}

    class BadParser:
        def parse(self, _path: Path):
            yield BadChunk()

    with patch.object(dispatch, "ensure_parsers_loaded", autospec=True), patch(
        "local_rag.plugins.registry.get_parser_registry",
        autospec=True,
    ) as reg:
        reg.return_value.get.return_value = BadParser
        with pytest.raises(PluginContractViolation):
            list(dispatch.parse_via_registry(str(filepath)))


def test_vectorstore_load_raises_dimension_mismatch() -> None:
    from local_rag.vectorstore.chroma_binding import VectorStoreManager

    mgr = VectorStoreManager()
    with patch.object(mgr, "_embed_fn_doc", MagicMock()), patch(
        "local_rag.models.routing.resolve_embedding_server_url",
        return_value="http://model-server.test",
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.open_or_create_collection",
        return_value=MagicMock(),
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.validate_stored_dimensions",
        return_value="dimension mismatch",
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_binding.load_provider_embedding_functions",
        return_value=(MagicMock(), MagicMock()),
        autospec=True,
    ), patch(
        "local_rag.vectorstore.chroma_client.create_chroma_client",
        return_value=MagicMock(),
        autospec=True,
    ):
        from local_rag.ingest.errors import DimensionMismatch

        with pytest.raises(DimensionMismatch):
            mgr.load(force=True)
