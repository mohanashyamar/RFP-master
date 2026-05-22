"""FastAPI factory uses explicit CORS origins, not wildcard."""

from __future__ import annotations

import os
from unittest.mock import patch

from local_rag.adapters.fastapi.factory import _cors_allowed_origins


def test_cors_defaults_to_local_studio_ports_in_dev_mode() -> None:
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("CORS_ALLOWED_ORIGINS", None)
        with patch("local_rag.adapters.fastapi.factory.is_dev_mode", return_value=True):
            origins = _cors_allowed_origins()
    assert "http://localhost:3000" in origins
    assert "http://localhost:3001" in origins
    assert "*" not in origins


def test_cors_empty_when_not_dev_and_no_env() -> None:
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("CORS_ALLOWED_ORIGINS", None)
        with patch("local_rag.adapters.fastapi.factory.is_dev_mode", return_value=False):
            assert _cors_allowed_origins() == []


def test_cors_reads_env_list() -> None:
    with patch.dict(
        os.environ,
        {"CORS_ALLOWED_ORIGINS": "https://app.example.com, https://bench.example.com"},
        clear=False,
    ):
        origins = _cors_allowed_origins()
    assert origins == ["https://app.example.com", "https://bench.example.com"]
