"""BM25 HMAC key requires encryption key or explicit local dev deploy profile."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from local_rag.index import bm25_store
from local_rag.runtime.security_flags import freeze_runtime_security_flags, reset_runtime_security_flags_for_tests


def _freeze_deploy_profile(monkeypatch: pytest.MonkeyPatch, profile: str) -> None:
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", profile)
    reset_runtime_security_flags_for_tests()
    freeze_runtime_security_flags()


def test_hmac_key_requires_key_or_dev_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SMARTD_BM25_HMAC_KEY", raising=False)
    _freeze_deploy_profile(monkeypatch, "prod-docker")
    mock_config = MagicMock()
    mock_config.SMARTD_DB_ENCRYPTION_KEY = ""
    with (
        patch("local_rag.index.bm25_store.config", mock_config),
        pytest.raises(RuntimeError, match="SMARTD_DB_ENCRYPTION_KEY"),
    ):
        bm25_store._hmac_key()


def test_hmac_key_allows_dev_mode_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SMARTD_BM25_HMAC_KEY", raising=False)
    _freeze_deploy_profile(monkeypatch, "dev-docker")
    mock_config = MagicMock()
    mock_config.SMARTD_DB_ENCRYPTION_KEY = ""
    with patch("local_rag.index.bm25_store.config", mock_config):
        key = bm25_store._hmac_key()
    assert key == bm25_store._DEFAULT_DEV_KEY.encode("utf-8")
