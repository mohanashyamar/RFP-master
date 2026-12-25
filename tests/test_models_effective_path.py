"""Local model path resolution for runtime load."""

from __future__ import annotations

from pathlib import Path

from local_rag.embeddings.registry import effective_embedding_model, effective_reranker_model


def test_effective_model_uses_hub_id_when_not_installed() -> None:
    assert effective_embedding_model("BAAI/bge-small-en-v1.5") == "BAAI/bge-small-en-v1.5"
    assert effective_reranker_model("BAAI/bge-reranker-base") == "BAAI/bge-reranker-base"


def test_effective_model_uses_hub_id_when_local_dir_exists(tmp_path: Path) -> None:
    """Local file resolution was removed; the model server loads the hub id."""
    fake = tmp_path / "fake-bge"
    fake.mkdir()
    assert effective_embedding_model("BAAI/bge-small-en-v1.5") == "BAAI/bge-small-en-v1.5"
