"""Credential store encryption and scope isolation."""

from __future__ import annotations

import base64
import json
import os
from unittest.mock import patch

import pytest

from local_rag.db_crypto import reset_key_cache_for_tests
from local_rag.design import credentials as cred_mod

from tests.fixture_secrets import fixture_api_key, upsert_test_credential_fields


@pytest.fixture
def cred_store_path(tmp_path, monkeypatch):
    ws = tmp_path / "projects" / "_workspace"
    ws.mkdir(parents=True)
    root = tmp_path / "projects" / "_workspace"
    monkeypatch.setattr(
        "local_rag.workspace.loader.workspace_root",
        lambda: root,
    )
    monkeypatch.setattr(cred_mod, "workspace_root", lambda: root)
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path))
    return ws / "credentials.json"


def _test_key_b64() -> str:
    return base64.b64encode(b"x" * 32).decode("ascii")


def test_list_never_returns_api_key(cred_store_path) -> None:
    with patch.dict(os.environ, {"SMARTD_DB_ENCRYPTION_KEY": _test_key_b64()}):
        from local_rag.config import reload_runtime_config

        reload_runtime_config()
        reset_key_cache_for_tests()
        cred_mod.upsert_credential(
            **upsert_test_credential_fields(
                label="OpenAI",
                provider="openai",
                key_label="list",
            ),
        )
    listed = cred_mod.list_credentials()
    assert len(listed) == 1
    assert "api_key" not in listed[0]
    raw = json.loads(cred_store_path.read_text(encoding="utf-8"))
    stored = raw["scopes"]["default"]["credentials"][0]["api_key"]
    assert stored != fixture_api_key("list")
    assert stored.startswith("enc:v1:")


def test_round_trip_decrypt(cred_store_path) -> None:
    with patch.dict(os.environ, {"SMARTD_DB_ENCRYPTION_KEY": _test_key_b64()}):
        from local_rag.config import reload_runtime_config

        reload_runtime_config()
        reset_key_cache_for_tests()
        created = cred_mod.upsert_credential(
            **upsert_test_credential_fields(
                label="TIR",
                provider="tir",
                key_label="round-trip",
            ),
        )
    secret = cred_mod.get_credential_secret(created["id"])
    assert secret is not None
    assert secret["api_key"] == fixture_api_key("round-trip")


def test_legacy_plaintext_migrates_on_read(cred_store_path) -> None:
    cred_store_path.write_text(
        json.dumps({
            "scopes": {
                "default": {
                    "credentials": [{
                        "id": "cred-legacy",
                        "label": "Legacy",
                        "provider": "openai",
                        "api_key": "plain-key",
                        "base_url": None,
                    }],
                },
            },
        }),
        encoding="utf-8",
    )
    secret = cred_mod.get_credential_secret("cred-legacy")
    assert secret is not None
    assert secret["api_key"] == "plain-key"


def test_scope_isolation(cred_store_path) -> None:
    cred_mod.upsert_credential(
        **upsert_test_credential_fields(
            label="A",
            provider="openai",
            key_label="tenant-a",
            scope="tenant-a",
        ),
    )
    cred_mod.upsert_credential(
        **upsert_test_credential_fields(
            label="B",
            provider="openai",
            key_label="tenant-b",
            scope="tenant-b",
        ),
    )
    assert len(cred_mod.list_credentials(scope="tenant-a")) == 1
    assert cred_mod.get_credential_secret(
        cred_mod.list_credentials(scope="tenant-a")[0]["id"],
        scope="tenant-a",
    )["api_key"] == fixture_api_key("tenant-a")
    assert cred_mod.get_credential_secret(
        cred_mod.list_credentials(scope="tenant-a")[0]["id"],
        scope="tenant-b",
    ) is None
