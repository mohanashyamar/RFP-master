"""Embedding requests send the hub id to the model server."""

from __future__ import annotations

from types import SimpleNamespace

from local_rag.providers.factory import _model_server_payload_id


def test_model_server_payload_uses_repo_id_when_catalog_dir_is_set() -> None:
    row = SimpleNamespace(local_dir="/models/embedding/BAAI__bge-small-en-v1.5")
    assert _model_server_payload_id("BAAI/bge-small-en-v1.5", row) == "BAAI/bge-small-en-v1.5"
