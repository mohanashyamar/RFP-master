"""Egress policy tests."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from local_rag.security.egress_policy import validate_provider_base_url
from tests.test_network_constants import AWS_METADATA_IPV4


def test_blocks_metadata_endpoint() -> None:
    result = validate_provider_base_url(f"http://{AWS_METADATA_IPV4}/latest/meta-data/")
    assert result.allowed is False


def test_allows_openai_host() -> None:
    result = validate_provider_base_url("https://api.openai.com/v1")
    assert result.allowed is True


def test_allows_social_sign_in_hosts() -> None:
    for url in (
        "https://accounts.google.com/.well-known/openid-configuration",
        "https://login.microsoftonline.com/common/v2.0/.well-known/openid-configuration",
        "https://github.com/login/oauth/authorize",
        "https://appleid.apple.com/.well-known/openid-configuration",
    ):
        assert validate_provider_base_url(url).allowed is True


def test_blocks_localhost_without_dev_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROVIDER_EGRESS_ALLOW_LOCALHOST", raising=False)
    with patch("local_rag.security.egress_policy.is_dev_mode", return_value=False):
        result = validate_provider_base_url("http://127.0.0.1:11434/v1")
    assert result.allowed is False


def test_allows_localhost_in_dev_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROVIDER_EGRESS_ALLOW_LOCALHOST", "1")
    result = validate_provider_base_url("http://127.0.0.1:11434/v1")
    assert result.allowed is True
