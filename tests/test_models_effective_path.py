"""Local model path resolution for runtime load."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from local_rag.embeddings.registry import effective_embedding_model, effective_reranker_model


def test_effective_model_uses_hub_id_when_not_installed() -> None:
    with patch("local_rag.embeddings.registry.resolve_model_path", return_value=None):
        assert effective_embedding_model("BAAI/bge-small-en-v1.5") == "BAAI/bge-small-en-v1.5"
        assert effective_reranker_model("BAAI/bge-reranker-base") == "BAAI/bge-reranker-base"


def test_effective_model_uses_local_dir_when_installed(tmp_path: Path) -> None:
    fake = tmp_path / "fake-bge"
    fake.mkdir()
    with patch("local_rag.embeddings.registry.resolve_model_path", return_value=fake):
        assert effective_embedding_model("BAAI/bge-small-en-v1.5") == str(fake)
