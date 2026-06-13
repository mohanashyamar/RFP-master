"""Unit tests for global model catalog schema helpers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from local_rag.compatibility.types import ModelSpec
from local_rag.db.model_catalog_paths import compute_local_dir, model_class_for_catalog_role, models_root
from local_rag.db.model_catalog_store import catalog_row_from_legacy_json, row_to_model_spec_dict
from local_rag.db.model_catalog_types import ModelClass, ModelStatus


def test_compute_local_dir_offline_embedding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODELS_ROOT", "/models")
    path = compute_local_dir(ModelClass.OFFLINE_EMBEDDING, "BAAI/bge-m3")
    assert path == "/models/embedding/BAAI__bge-m3"


def test_compute_local_dir_online_llm_is_none() -> None:
    assert compute_local_dir(ModelClass.ONLINE_LLM, "gpt-4o") is None


def test_model_class_for_catalog_role() -> None:
    assert model_class_for_catalog_role("rerank") == ModelClass.OFFLINE_RERANKING
    assert model_class_for_catalog_role("embedding") == ModelClass.OFFLINE_EMBEDDING


def test_legacy_catalog_json_maps_to_model_spec() -> None:
    catalog_path = Path(__file__).resolve().parent.parent / "alembic" / "seeds" / "catalog.json"
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    entry = next(m for m in data["models"] if m["id"] == "BAAI/bge-m3")
    row = catalog_row_from_legacy_json(entry)
    assert row.model_class == ModelClass.OFFLINE_EMBEDDING
    assert row.status == ModelStatus.ACTIVE
    assert row.local_dir == f"{models_root()}/embedding/BAAI__bge-m3"
    spec = ModelSpec.from_dict(row_to_model_spec_dict(row))
    assert spec.id == "BAAI/bge-m3"
    assert spec.dimensions == 1024
    assert spec.query_style == "bge"


def test_cloud_only_legacy_row_has_no_local_dir() -> None:
    catalog_path = Path(__file__).resolve().parent.parent / "alembic" / "seeds" / "catalog.json"
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    entry = next(m for m in data["models"] if m["id"] == "cohere/embed-v4.0")
    row = catalog_row_from_legacy_json(entry)
    assert row.cloud_inference_provider == "cohere_cloud"
    assert row.local_dir is None
