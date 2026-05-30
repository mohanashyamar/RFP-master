"""RaaS gap mitigation tests."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from local_rag.retrieval.providers.bm25_sparse import BM25SparseProvider, bm25_max_chunks


def test_bm25_circuit_breaker_skips_large_corpus(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BM25_MAX_CHUNKS", "2")
    store = MagicMock()
    store._bm25_payload = {"ids": ["a", "b", "c"], "documents": ["x", "y", "z"]}
    provider = BM25SparseProvider(store)
    assert provider.is_ready() is False
    assert provider.skipped_large_corpus is True
    assert provider.search("query", top_k=5) == []


def test_bm25_max_chunks_default_is_positive() -> None:
    assert bm25_max_chunks() >= 0


def test_streaming_upload_enforces_max_bytes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from api.services.streaming_upload import write_upload_stream

    monkeypatch.setenv("MAX_UPLOAD_BYTES", "10")
    upload = AsyncMock()
    upload.read = AsyncMock(side_effect=[b"x" * 8, b"yyy", b""])
    dest = tmp_path / "large.bin"

    async def _run() -> None:
        with pytest.raises(ValueError, match="maximum upload size"):
            await write_upload_stream(upload, dest)

    asyncio.run(_run())
    assert not dest.exists()


def test_streaming_upload_writes_without_full_buffer(tmp_path: Path) -> None:
    from api.services.streaming_upload import write_upload_stream

    upload = AsyncMock()
    upload.read = AsyncMock(side_effect=[b"hello", b" world", b""])
    dest = tmp_path / "doc.txt"

    async def _run() -> int:
        return await write_upload_stream(upload, dest)

    size = asyncio.run(_run())
    assert size == 11
    assert dest.read_text(encoding="utf-8") == "hello world"
