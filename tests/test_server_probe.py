"""Live model-server capabilities probe."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.models.server_probe import clear_server_probe_cache, model_availability_on_server


def test_model_availability_lazy_hf(monkeypatch) -> None:
    monkeypatch.setenv("MODEL_SERVER_BGE_URL", "http://model-server-bge:8002")
    clear_server_probe_cache()
    caps = {
        "server_id": "model-server-bge",
        "policy": "lazy_hf",
        "local_models": [],
        "loaded": {"embedding": [], "rerank": []},
    }
    with patch(
        "local_rag.models.server_probe.fetch_server_capabilities",
        return_value=caps,
    ):
        out = model_availability_on_server("model-server-bge", "BAAI/bge-base-en-v1.5", role="embedding")
    assert out["installed"] is True
    assert out["status"] == "lazy"


def test_model_availability_local(monkeypatch) -> None:
    monkeypatch.setenv("MODEL_SERVER_BGE_URL", "http://model-server-bge:8002")
    clear_server_probe_cache()
    caps = {
        "policy": "lazy_hf",
        "local_models": ["BAAI/bge-m3"],
        "loaded": {"embedding": [], "rerank": []},
    }
    with patch(
        "local_rag.models.server_probe.fetch_server_capabilities",
        return_value=caps,
    ):
        out = model_availability_on_server("model-server-bge", "BAAI/bge-m3", role="embedding")
    assert out["status"] == "local"
    assert out["installed"] is True


def test_model_availability_unreachable(monkeypatch) -> None:
    monkeypatch.delenv("MODEL_SERVER_BGE_URL", raising=False)
    clear_server_probe_cache()
    with patch("local_rag.models.server_probe.fetch_server_capabilities", return_value=None):
        out = model_availability_on_server("model-server-bge", "BAAI/bge-m3", role="embedding")
    assert out["installed"] is False
    assert out["status"] == "unreachable"
