"""Org-scoped KB status reads the org vector store, not the default preload store."""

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


def test_read_org_kb_status_uses_org_runtime_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, str] = {}

    def fake_build_org_snapshot(org_id: str, project_ids: list[str]):
        captured["org_id"] = org_id
        snap = MagicMock()
        manifest = MagicMock()
        return snap, manifest

    def fake_project_runtime_scope(manifest, snapshot):
        captured["scoped"] = "yes"

        class _Ctx:
            def __enter__(self):
                return snapshot

            def __exit__(self, *args):
                return False

        return _Ctx()

    monkeypatch.setattr(
        "local_rag.org.kb_status.project_ids_for_org",
        lambda org_id: ["rfp"] if org_id == "rfp" else [],
    )
    monkeypatch.setattr(
        "local_rag.org.kb_status.build_org_snapshot",
        fake_build_org_snapshot,
    )
    monkeypatch.setattr(
        "local_rag.org.kb_status.project_runtime_scope",
        fake_project_runtime_scope,
    )
    monkeypatch.setattr(
        "local_rag.org.kb_status.vectorstore.sync_vectorstore_if_kb_rebuilt_externally",
        lambda: None,
    )
    monkeypatch.setattr(
        "local_rag.org.kb_status.vectorstore.is_ready",
        lambda: True,
    )
    monkeypatch.setattr(
        "local_rag.org.kb_status.vectorstore.status",
        lambda: KBStatus(
            ready=True,
            chunk_count=282,
            source_files=["doc.pdf"],
            embedding_model="BAAI/bge-small-en-v1.5",
            db_path=str(Path("projects/_workspace/orgs/rfp/vector_db")),
            collection_name="rfp_kb",
        ),
    )

    status = read_org_kb_status("rfp")

    assert captured["org_id"] == "rfp"
    assert captured["scoped"] == "yes"
    assert status.chunk_count == 282
    assert status.collection_name == "rfp_kb"
