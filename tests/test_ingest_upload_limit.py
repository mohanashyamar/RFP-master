"""Product ingest upload enforces MAX_UPLOAD_BYTES (tests use KB-scale limits only)."""

from __future__ import annotations

from unittest.mock import patch

from api.routes import ingest


def test_upload_too_large_detail_returns_message() -> None:
    with patch.object(ingest, "MAX_UPLOAD_BYTES", 1024):
        detail = ingest._upload_too_large_detail(1025)
    assert detail is not None
    assert "File too large" in detail


def test_upload_too_large_detail_within_limit_returns_none() -> None:
    with patch.object(ingest, "MAX_UPLOAD_BYTES", 1024):
        assert ingest._upload_too_large_detail(1024) is None
