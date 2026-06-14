"""Per-organization retrieval tuning configuration."""

from __future__ import annotations

import pytest

from local_rag.db.org_retrieval_config_resolve import (
    effective_org_retrieval_payload,
    org_retrieval_env_updates,
)
from local_rag.db.org_retrieval_config_store import upsert_org_retrieval_config
from local_rag.db.org_retrieval_config_types import OrgRetrievalConfigRow


def test_org_retrieval_env_updates_empty_without_row(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "local_rag.db.org_retrieval_config_resolve.get_org_retrieval_config",
        lambda org_id: None,
    )
    assert org_retrieval_env_updates("acme") == {}


def test_org_retrieval_env_updates_maps_row(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgRetrievalConfigRow(
        org_id="acme",
        values={"VECTOR_FETCH_PER_QUERY": "40", "RESCUE_MODE": "on"},
        updated_at=None,
    )
    monkeypatch.setattr(
        "local_rag.db.org_retrieval_config_resolve.get_org_retrieval_config",
        lambda org_id: row if org_id == "acme" else None,
    )
    updates = org_retrieval_env_updates("acme")
    assert updates["VECTOR_FETCH_PER_QUERY"] == "40"
    assert updates["RESCUE_MODE"] == "on"


def test_effective_org_retrieval_payload_merges_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "local_rag.db.org_retrieval_config_resolve.platform_retrieval_defaults",
        lambda: {"VECTOR_FETCH_PER_QUERY": "20", "RESCUE_MODE": "off"},
    )
    row = OrgRetrievalConfigRow(
        org_id="acme",
        values={"VECTOR_FETCH_PER_QUERY": "40"},
        updated_at=None,
    )
    monkeypatch.setattr(
        "local_rag.db.org_retrieval_config_resolve.get_org_retrieval_config",
        lambda org_id: row,
    )
    payload = effective_org_retrieval_payload("acme")
    assert payload["configured"] is True
    assert payload["values"]["VECTOR_FETCH_PER_QUERY"] == "40"
    assert payload["values"]["RESCUE_MODE"] == "off"
    assert payload["overrides"] == {"VECTOR_FETCH_PER_QUERY": "40"}


def test_upsert_org_retrieval_config_requires_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    with pytest.raises(RuntimeError, match="postgres"):
        upsert_org_retrieval_config("acme", values={"VECTOR_FETCH_PER_QUERY": "30"})
