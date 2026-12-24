"""Part 2 ingest pipeline remediation tests."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.ingest.chunk_meta import chunk_item_to_chroma_meta
from local_rag.ingest.file_state import INGEST_STATE_VERSION, load_file_hashes, save_file_hashes
from local_rag.ingest.incremental import apply_incremental_ingest


def test_corpus_tags_doc_tags_override_global(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "local_rag.security.document_acl.acl_fields_for_ingest",
        lambda: {"access_mode": "open"},
    )
    monkeypatch.setenv(
        "INGEST_CORPUS_TAGS",
        '{"corpus_type": "static_env"}',
    )
    item = {
        "embed_text": "x" * 50,
        "content_hash": "h1",
        "page": 1,
        "total": 1,
        "heading": "",
        "doc_tags": {"corpus_type": "llm_value"},
    }
    meta = chunk_item_to_chroma_meta(
        item,
        source="doc.txt",
        file_type="txt",
        doc_hash="abc",
        ingested_at="2026-01-01T00:00:00Z",
        chunk_index=0,
        scope_fields={"project_id": "proj-a", "org_id": "org-a"},
    )
    assert meta["corpus_type"] == "llm_value"


def test_duplicate_content_hash_removes_excess_old_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACTIVE_VECTOR_BACKEND", "chroma")
    monkeypatch.setattr(
        "local_rag.ingest.chunk_meta.scope_fields_for_active_project",
        lambda: {"org_id": "org-test", "project_id": "proj-test"},
    )
    monkeypatch.setattr(
        "local_rag.security.document_acl.acl_fields_for_ingest",
        lambda: {"access_mode": "open"},
    )
    from local_rag.org.context import reset_active_org_id, set_active_org_id

    org_token = set_active_org_id("org-test")
    collection = MagicMock()
    collection.get.return_value = {
        "ids": ["chunk_a", "chunk_b"],
        "metadatas": [
            {"content_hash": "dup_hash", "source": "doc.txt"},
            {"content_hash": "dup_hash", "source": "doc.txt"},
        ],
    }

    def batch_add(_coll, _embed, ids, docs, metas) -> None:
        pass

    filepath = MagicMock()
    filepath.name = "doc.txt"
    filepath.suffix = ".txt"

    added, deleted, unchanged, _new_ids, removed_ids, _errors = apply_incremental_ingest(
        collection,
        MagicMock(),
        filepath,
        [
            {
                "embed_text": "same content here with enough length",
                "content_hash": "dup_hash",
                "page": 1,
                "total": 1,
                "heading": "",
            },
        ],
        doc_hash="abc",
        ingested_at="2026-01-01T00:00:00Z",
        batch_add=batch_add,
    )
    reset_active_org_id(org_token)
    assert added == 0
    assert deleted == 1
    assert removed_ids == ["chunk_b"]
    assert unchanged == 1


def test_ingest_state_versioned_format(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project_dir = tmp_path / "demo"
    project_dir.mkdir()
    monkeypatch.setattr(
        "local_rag.project.loader.project_dir",
        lambda _pid: project_dir,
    )
    save_file_hashes("demo", {"a.txt": "fullhash123"}, allow_legacy=True)
    loaded = load_file_hashes("demo", allow_legacy=True)
    assert loaded == {"a.txt": "fullhash123"}
    raw = (project_dir / "ingest_state.json").read_text(encoding="utf-8")
    assert f'"version": {INGEST_STATE_VERSION}' in raw
    assert '"ingest_config_fingerprint"' in raw


def test_build_database_requires_org_id_without_project(tmp_path: Path) -> None:
    doc = tmp_path / "a.txt"
    doc.write_text("hello world content", encoding="utf-8")
    from local_rag.org.isolation import OrgIsolationError

    with patch(
        "local_rag.ingest.build_db.resolve_ingest_project_id",
        return_value=None,
    ), patch(
        "local_rag.ingest.org_context.resolve_ingest_project_id",
        return_value=None,
    ), patch(
        "local_rag.ingest.org_context.require_org_for_ingest",
        side_effect=OrgIsolationError("no org"),
    ):
        from local_rag.ingest.build_db import build_database

        with pytest.raises(OrgIsolationError, match="no org"):
            build_database([str(doc)])
