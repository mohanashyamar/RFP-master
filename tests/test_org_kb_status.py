"""Org-scoped KB status reads per-project collections."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from local_rag.index.types import KBStatus
from local_rag.org.kb_status import read_org_kb_status


def test_read_org_kb_status_without_collections() -> None:
    status = read_org_kb_status("missing-org")
    assert status.ready is False
    assert status.chunk_count == 0
    assert "no collections" in status.message.lower()


def test_read_org_kb_status_aggregates_per_project(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    status_calls = 0

    monkeypatch.setattr(
        "local_rag.org.kb_status.project_ids_for_org",
        lambda org_id: ["rfp", "other"] if org_id == "rfp" else [],
    )
    monkeypatch.setattr(
        "local_rag.org.kb_status.load_manifest",
        lambda pid: MagicMock(project_id=pid, index={}),
    )
    monkeypatch.setattr(
        "local_rag.org.kb_status.RuntimeSnapshot.from_manifest",
        lambda manifest: MagicMock(),
    )
    monkeypatch.setattr(
        "local_rag.org.kb_status.vectorstore.sync_vectorstore_if_kb_rebuilt_externally",
        lambda: None,
    )
    monkeypatch.setattr("local_rag.org.kb_status.vectorstore.load", lambda: True)
    monkeypatch.setattr(
        "local_rag.org.kb_status.vectorstore.is_ready",
        lambda: True,
    )
    def fake_status() -> KBStatus:
        nonlocal status_calls
        status_calls += 1
        return KBStatus(
            ready=True,
            chunk_count=100,
            source_files=["doc.pdf"],
            embedding_model="BAAI/bge-small-en-v1.5",
            db_path=str(Path("projects/_workspace/orgs/rfp/vector_db")),
            collection_name="rfp_kb",
        )

    monkeypatch.setattr("local_rag.org.kb_status.vectorstore.status", fake_status)

    status = read_org_kb_status("rfp")

    assert status_calls == 2
    assert status.chunk_count == 200
    assert "per-project" in status.collection_name
