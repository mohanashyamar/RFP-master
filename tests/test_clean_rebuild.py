"""Atomic clean-first ingest backup and rollback."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from local_rag.ingest.clean_rebuild import CleanFirstGuard, prepare_clean_rebuild


def test_prepare_clean_rebuild_raises_when_delete_fails() -> None:
    client = MagicMock()
    client.get_collection.side_effect = Exception("missing")
    client.delete_collection.side_effect = RuntimeError("locked")
    with pytest.raises(RuntimeError, match="clean_first failed"):
        prepare_clean_rebuild(client, "main", MagicMock())


def test_clean_first_guard_rollback_calls_delete_and_create() -> None:
    client = MagicMock()
    backup = MagicMock()
    backup.get.return_value = {"ids": [], "documents": [], "metadatas": [], "embeddings": []}
    client.get_collection.return_value = backup
    guard = CleanFirstGuard(
        client=client,
        collection_name="main",
        backup_name="main__pre_clean_backup",
        had_prior_data=True,
    )
    embed = MagicMock()
    guard.rollback(embed)
    client.delete_collection.assert_called()
    client.create_collection.assert_called()
