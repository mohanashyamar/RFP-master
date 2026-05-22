"""BM25 HMAC key requires encryption key or explicit dev mode."""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from local_rag.index import bm25_store


def test_hmac_key_requires_key_or_dev_mode() -> None:
    with (
        patch.object(bm25_store.config, "RFP_DB_ENCRYPTION_KEY", ""),
        patch.dict(os.environ, {}, clear=False),
    ):
        os.environ.pop("LOCAL_RAG_DEV_MODE", None)
        with pytest.raises(RuntimeError, match="RFP_DB_ENCRYPTION_KEY"):
            bm25_store._hmac_key()


def test_hmac_key_allows_dev_mode_fallback() -> None:
    with (
        patch.object(bm25_store.config, "RFP_DB_ENCRYPTION_KEY", ""),
        patch.dict(os.environ, {"LOCAL_RAG_DEV_MODE": "1"}, clear=False),
    ):
        key = bm25_store._hmac_key()
    assert key == bm25_store._DEFAULT_DEV_KEY.encode("utf-8")
