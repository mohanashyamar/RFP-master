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
