"""Download worker delegates storage to the BGE model-server."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from api.services.model_download_client import RemoteDownloadProgress
from api.workers import model_download_worker as worker
from local_rag.db.model_catalog_types import ModelCatalogRow, ModelClass, ModelStatus


def _sample_row() -> ModelCatalogRow:
    return ModelCatalogRow(
        id="id-1",
        org_id=None,
        repo_id="BAAI/bge-m3",
        display_name="bge-m3",
        model_class=ModelClass.OFFLINE_EMBEDDING,
        status=ModelStatus.PENDING,
        download_pct=0,
        error_message=None,
        local_dir="/models/embedding/BAAI__bge-m3",
        base_url=None,
        api_key_enc=None,
        provider_tag=None,
        embedding_dim=1024,
        max_tokens=512,
        query_style=None,
        embedding_family=None,
        tags=(),
        hf_downloads=None,
        hf_likes=None,
        cloud_inference_provider=None,
        cloud_model_id=None,
        compatible_rerankers=(),
        endpoint=None,
        recommended_chunk_tokens=None,
        recommended_overlap_tokens=None,
        rerank_passage_tokens=None,
        min_recommended_ram_gb=None,
        block_on_insufficient_hardware=False,
        tier="curated",
        provider="local",
        role="embedding",
        created_at=None,
        activated_at=None,
        updated_at=None,
    )


def test_run_model_download_completes_when_model_server_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = _sample_row()
    progress = [
        RemoteDownloadProgress(model_id="id-1", status="running", download_pct=40, error_message=None),
        RemoteDownloadProgress(model_id="id-1", status="completed", download_pct=100, error_message=None),
    ]

    monkeypatch.setattr(worker, "get_catalog_row_by_id", lambda _model_id: row)
    monkeypatch.setattr(worker, "set_catalog_status", MagicMock())
    monkeypatch.setattr(worker, "update_download_progress", MagicMock())
    monkeypatch.setattr(worker, "start_remote_download", lambda **kwargs: True)
    monkeypatch.setattr(
        worker,
        "fetch_remote_download_progress",
        lambda _model_id: progress.pop(0),
    )
    async def fake_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(worker.asyncio, "sleep", fake_sleep)

    import asyncio

    asyncio.run(worker.run_model_download("id-1"))

    worker.set_catalog_status.assert_any_call(
        "id-1",
        ModelStatus.ACTIVE,
        download_pct=100,
        error_message=None,
    )
