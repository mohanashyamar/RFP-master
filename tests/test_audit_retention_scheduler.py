"""Tests for audit retention background scheduler."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from local_rag.db.audit_retention_scheduler import (
    audit_retention_purge_interval_seconds,
    run_audit_retention_purge_once,
    shutdown_audit_retention_scheduler,
    start_audit_retention_scheduler,
)


def test_audit_retention_purge_interval_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUDIT_RETENTION_PURGE_INTERVAL_HOURS", "6")
    assert audit_retention_purge_interval_seconds() == 6 * 3600


def test_run_audit_retention_purge_once_without_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "local_rag.db.audit_retention_scheduler.is_postgres_store_enabled",
        lambda: False,
    )
    assert run_audit_retention_purge_once() == {}


def test_scheduler_start_shutdown_no_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "local_rag.db.audit_retention_scheduler.is_postgres_store_enabled",
        lambda: False,
    )
    start_audit_retention_scheduler()
    shutdown_audit_retention_scheduler()


def test_scheduler_runs_purge(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUDIT_RETENTION_PURGE_INTERVAL_HOURS", "1")
    monkeypatch.setattr(
        "local_rag.db.audit_retention_scheduler.is_postgres_store_enabled",
        lambda: True,
    )
    with patch(
        "local_rag.db.audit_retention_scheduler.purge_expired_audit_logs_all_orgs",
        return_value={"acme": 3},
    ) as purge_mock:
        with patch("local_rag.db.audit_retention_scheduler._scheduler_stop.wait", return_value=True):
            start_audit_retention_scheduler()
            shutdown_audit_retention_scheduler()
    purge_mock.assert_called()
