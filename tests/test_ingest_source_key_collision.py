"""Basename collision regression tests for incremental ingest."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from local_rag.ingest.incremental import apply_incremental_ingest


def test_basename_collision_does_not_delete_other_path_chunks(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ACTIVE_VECTOR_BACKEND", "chroma")
    collection = MagicMock()
    staging = tmp_path / "stage"
    staging.mkdir()
    file_a = staging / "team-a" / "report.pdf"
    file_b = staging / "team-b" / "report.pdf"
    file_a.parent.mkdir(parents=True)
    file_b.parent.mkdir(parents=True)
    file_b.write_bytes(b"team b content")

    def get_side_effect(*_args, **kwargs):
        where = kwargs.get("where") or {}
        source_eq = where.get("source", {}).get("$eq", "")
        if source_eq == "team-a/report.pdf":
            return {
                "ids": ["chunk_other"],
                "metadatas": [{"content_hash": "hash_other", "source": "team-a/report.pdf"}],
            }
        return {"ids": [], "metadatas": []}

    collection.get.side_effect = get_side_effect

    added_batches: list[int] = []

    def batch_add(_coll, _embed, _ids, _docs, _metas) -> None:
        added_batches.append(len(_docs))

    cfg = MagicMock()
    cfg.ingest.legacy_basename_source_keys = False
    cfg.ingest.reject_chunks_without_hash = True
    cfg.ingest.max_chunk_embed_tokens = 512
    cfg.ingest.chunk_size_tokens = 512

    def _source_eq(clause: dict | None) -> str | None:
        if not clause:
            return None
        if "source" in clause:
            return clause["source"]["$eq"]
        for part in clause.get("$and") or []:
            if "source" in part:
                return part["source"]["$eq"]
        return None

    with patch("local_rag.ingest.incremental.active_rag_config", return_value=cfg), patch(
        "local_rag.ingest.incremental._enforce_chunk_token_cap",
        side_effect=lambda items, _name: items,
    ), patch(
        "local_rag.ingest.chunk_meta.scope_fields_for_active_project",
        return_value={"org_id": "org-test", "project_id": "proj-test"},
    ), patch(
        "local_rag.security.document_acl.acl_fields_for_ingest",
        return_value={"access_mode": "open"},
    ):
        added, deleted, _unchanged, _new_ids, _removed_ids, _errors = apply_incremental_ingest(
            collection,
            MagicMock(),
            file_b,
            [
                {
                    "embed_text": "team b chunk text long enough",
                    "content_hash": "hash_b",
                    "page": 1,
                    "total": 1,
                    "heading": "",
                },
            ],
            doc_hash="docb",
            ingested_at="2026-01-01T00:00:00Z",
            batch_add=batch_add,
            staging_roots=[staging],
        )

    assert added == 1
    assert deleted == 0
    where_calls = [
        call.kwargs.get("where") or call.args[0] if call.args else None
        for call in collection.get.call_args_list
    ]
    for clause in where_calls:
        if clause:
            assert _source_eq(clause) == "team-b/report.pdf"
