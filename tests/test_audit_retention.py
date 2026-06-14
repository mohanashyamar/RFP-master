"""Per-organization audit log retention."""

from __future__ import annotations

import pytest

from local_rag.db.audit_retention import (
    default_audit_retention_days,
    get_org_audit_retention_days,
    set_org_audit_retention_days,
)


def test_default_audit_retention_days(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUDIT_RETENTION_DAYS", "90")
    assert default_audit_retention_days() == 90


def test_get_org_audit_retention_days_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUDIT_RETENTION_DAYS", "180")
    monkeypatch.setattr(
        "local_rag.db.audit_retention.is_postgres_store_enabled",
        lambda: False,
    )
    assert get_org_audit_retention_days("acme") == 180


def test_set_org_audit_retention_days_requires_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    with pytest.raises(RuntimeError, match="postgres"):
        set_org_audit_retention_days("acme", 30)
