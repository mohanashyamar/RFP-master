"""Per-organization ingest configuration."""

from __future__ import annotations

import pytest

from local_rag.db.org_ingest_config_resolve import (
    resolve_ingest_max_files_per_start,
    resolve_ingest_org_chunk_quota,
    resolve_max_parsed_file_bytes,
)
from local_rag.db.org_ingest_config_types import OrgIngestConfigRow
from local_rag.db.org_ingest_config_store import upsert_org_ingest_config


def test_resolve_ingest_org_chunk_quota_falls_back_without_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INGEST_ORG_CHUNK_QUOTA", "1000")
    monkeypatch.setattr(
        "local_rag.db.org_ingest_config_resolve.get_org_ingest_config",
        lambda org_id: None,
    )
    assert resolve_ingest_org_chunk_quota("acme") == 1000


def test_resolve_ingest_org_chunk_quota_uses_org_row(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgIngestConfigRow(org_id="acme", chunk_quota=2500)
    monkeypatch.setattr(
        "local_rag.db.org_ingest_config_resolve.get_org_ingest_config",
        lambda org_id: row if org_id == "acme" else None,
    )
    assert resolve_ingest_org_chunk_quota("acme") == 2500


def test_resolve_ingest_max_files_per_start_uses_org_row(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgIngestConfigRow(org_id="acme", max_files_per_start=42)
    monkeypatch.setattr(
        "local_rag.db.org_ingest_config_resolve.get_org_ingest_config",
        lambda org_id: row if org_id == "acme" else None,
    )
    assert resolve_ingest_max_files_per_start("acme") == 42


def test_resolve_max_parsed_file_bytes_uses_org_row(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgIngestConfigRow(org_id="acme", max_file_bytes=999999)
    monkeypatch.setattr(
        "local_rag.db.org_ingest_config_resolve.get_org_ingest_config",
        lambda org_id: row if org_id == "acme" else None,
    )
    assert resolve_max_parsed_file_bytes("acme") == 999999


def test_upsert_org_ingest_config_requires_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    with pytest.raises(RuntimeError, match="postgres"):
        upsert_org_ingest_config("acme", chunk_quota=100)
