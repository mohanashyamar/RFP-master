from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.vectorstore.chroma_load import validate_stored_dimensions


def test_validate_stored_dimensions_ignores_probe_read_errors() -> None:
    collection = MagicMock()
    collection.count.return_value = 1
    collection.get.side_effect = RuntimeError("Internal error: Error finding id")
    embed_fn_query = MagicMock()
    embed_fn_query.get_embedding_dimension.return_value = 384

    with patch("local_rag.vectorstore.chroma_load.config.active_collection_name", return_value="smartd_kb"):
        mismatch = validate_stored_dimensions(collection, embed_fn_query, "BAAI/bge-small-en-v1.5")

    assert mismatch is None
