"""Per-organization BM25 storage configuration."""

from __future__ import annotations

import pytest

from local_rag.db.org_bm25_config_resolve import resolve_bm25_storage_config
from local_rag.db.org_bm25_config_types import BM25_BACKEND_S3, OrgBm25ConfigRow
from local_rag.db.org_bm25_config_store import upsert_org_bm25_config


def test_resolve_bm25_storage_config_uses_org_row(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgBm25ConfigRow(
        org_id="acme",
        storage_backend=BM25_BACKEND_S3,
        bucket_name="acme-bm25",
        prefix="sparse/",
        endpoint_url="https://s3.example.com",
        credentials_enc='{"access_key_id":"k","secret_access_key":"s"}',
        updated_at=None,
    )
    monkeypatch.setattr(
        "local_rag.db.org_bm25_config_resolve.get_org_bm25_config",
        lambda org_id: row if org_id == "acme" else None,
    )
    monkeypatch.setattr(
        "local_rag.db.org_bm25_config_resolve.decrypt_org_bm25_credentials",
        lambda row: {"access_key_id": "k", "secret_access_key": "s"},
    )
    cfg = resolve_bm25_storage_config("acme")
    assert cfg.storage_backend == BM25_BACKEND_S3
    assert cfg.bucket_name == "acme-bm25"
    assert cfg.prefix == "sparse/"
    assert cfg.access_key_id == "k"


def test_upsert_org_bm25_config_requires_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    with pytest.raises(RuntimeError, match="postgres"):
        upsert_org_bm25_config("acme", storage_backend="local")
