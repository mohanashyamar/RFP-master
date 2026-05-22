"""Product ingest upload enforces MAX_UPLOAD_BYTES (tests use KB-scale limits only)."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import HTTPException

from api.routes import ingest


def test_reject_if_upload_too_large_raises_413() -> None:
    with patch.object(ingest, "MAX_UPLOAD_BYTES", 1024):
        with pytest.raises(HTTPException) as exc_info:
            ingest._reject_if_upload_too_large(1025)
    assert exc_info.value.status_code == 413
    assert "File too large" in exc_info.value.detail


def test_reject_if_upload_within_limit_passes() -> None:
    with patch.object(ingest, "MAX_UPLOAD_BYTES", 1024):
        ingest._reject_if_upload_too_large(1024)
