"""Tests for structured retrieval audit logging."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from local_rag import config
from local_rag.retrieval_audit import log_retrieval_event


@pytest.fixture
def audit_log_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setitem(vars(config), "LOG_DIR", tmp_path)
    monkeypatch.setenv("RETRIEVAL_AUDIT_MODE", "on")
    return tmp_path


def test_writes_jsonl_when_enabled(audit_log_dir: Path) -> None:
    log_retrieval_event(
        tool="search_org_knowledge",
        query="security policy encryption",
        status="ok",
        result_count=2,
        sources=["policy.pdf"],
        top_score=0.82,
    )
    log_path = audit_log_dir / "retrieval_audit.jsonl"
    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["tool"] == "search_org_knowledge"
    assert entry["result_count"] == 2
    assert entry["sources"] == ["policy.pdf"]
    assert "security policy" not in entry.get("query", "")


def test_skips_when_disabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(vars(config), "LOG_DIR", tmp_path)
    monkeypatch.setenv("RETRIEVAL_AUDIT_MODE", "off")
    log_retrieval_event(
        tool="search_org_knowledge",
        query="q",
        status="ok",
        result_count=0,
        sources=[],
    )
    assert not (tmp_path / "retrieval_audit.jsonl").exists()


def test_postgres_path_writes_audit_log_not_jsonl(
    audit_log_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audit_calls: list[dict] = []

    def _capture_audit(**kwargs) -> None:
        audit_calls.append(kwargs)

    monkeypatch.setattr("local_rag.db.postgres.is_postgres_store_enabled", lambda: True)
    monkeypatch.setattr("local_rag.db.audit.audit_log", _capture_audit)
    log_retrieval_event(
        tool="search_org_knowledge",
        query="security policy encryption",
        status="ok",
        result_count=2,
        sources=["policy.pdf"],
        top_score=0.82,
        extra={"org_id": "org-a"},
    )
    assert len(audit_calls) == 1
    assert audit_calls[0]["action"] == "retrieval_event"
    assert audit_calls[0]["org_id"] == "org-a"
    assert "security policy" not in str(audit_calls[0].get("metadata", {}))
    assert not (audit_log_dir / "retrieval_audit.jsonl").exists()


def test_postgres_skips_without_org_id_not_jsonl(
    audit_log_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audit_calls: list[dict] = []

    monkeypatch.setattr("local_rag.db.postgres.is_postgres_store_enabled", lambda: True)
    monkeypatch.setattr("local_rag.org.context.get_active_org_id", lambda: None)
    monkeypatch.setattr(
        "local_rag.db.audit.audit_log",
        lambda **kwargs: audit_calls.append(kwargs),
    )
    log_retrieval_event(
        tool="search_org_knowledge",
        query="orphan query",
        status="ok",
        result_count=0,
        sources=[],
    )
    assert audit_calls == []
    assert not (audit_log_dir / "retrieval_audit.jsonl").exists()
