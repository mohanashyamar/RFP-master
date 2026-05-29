"""Chroma metadata mapping for ingest chunk payloads."""

from __future__ import annotations

from local_rag.ingest.chunk_meta import scope_fields_for_active_project
from local_rag.ingest.chunk_meta import chunk_item_to_chroma_meta
from local_rag.project.manifest import new_project_manifest
from local_rag.runtime_config.state import request_manifest_context
from local_rag.runtime_config.state import set_active_manifest


def test_chunk_item_to_chroma_meta_includes_parent_fields() -> None:
    meta = chunk_item_to_chroma_meta(
        {
            "page": 1,
            "total": 3,
            "heading": "Security > Encryption",
            "rerank_text": "child",
            "section_id": "sec-1",
            "parent_text": "Full section",
            "content_hash": "abc",
            "ingest_source": "test",
        },
        source="policy.pdf",
        file_type="pdf",
        doc_hash="dh1",
        ingested_at="2026-01-01T00:00:00Z",
        chunk_index=7,
    )
    assert meta["section_id"] == "sec-1"
    assert meta["parent_text"] == "Full section"
    assert meta["chunk_index"] == 7


def test_scope_fields_use_request_manifest_first(monkeypatch) -> None:
    monkeypatch.setattr(
        "local_rag.org.storage.resolve_project_org_context",
        lambda _project_id: ("org-a", "node-1"),
    )
    manifest = new_project_manifest("proj-a", display_name="Project A")
    with request_manifest_context(manifest):
        fields = scope_fields_for_active_project()
    assert fields["project_id"] == "proj-a"
    assert fields["org_id"] == "org-a"
    assert fields["structure_node_id"] == "node-1"


def test_scope_fields_preserve_project_id_when_org_resolution_fails(monkeypatch) -> None:
    manifest = new_project_manifest("proj-a", display_name="Project A")

    def _raise_resolution_error(_project_id: str):
        raise RuntimeError("resolver failed")

    monkeypatch.setattr(
        "local_rag.org.storage.resolve_project_org_context",
        _raise_resolution_error,
    )
    with request_manifest_context(manifest):
        fields = scope_fields_for_active_project()
    assert fields == {"project_id": "proj-a"}


def test_scope_fields_ignore_global_active_manifest(monkeypatch) -> None:
    monkeypatch.setattr(
        "local_rag.org.storage.resolve_project_org_context",
        lambda _project_id: ("org-a", "node-1"),
    )
    manifest = new_project_manifest("proj-a", display_name="Project A")
    set_active_manifest(manifest)
    try:
        assert scope_fields_for_active_project() == {}
    finally:
        set_active_manifest(None)
