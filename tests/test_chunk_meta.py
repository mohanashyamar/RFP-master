"""Chroma metadata mapping for ingest chunk payloads."""

from __future__ import annotations

import pytest

from local_rag.ingest.chunk_meta import chunk_item_to_chroma_meta, scope_fields_for_active_project
from local_rag.org.isolation import OrgIsolationError
from local_rag.project.manifest import new_project_manifest
from local_rag.runtime_config.state import request_manifest_context


def test_chunk_item_to_chroma_meta_includes_parent_fields(monkeypatch) -> None:
    monkeypatch.setattr(
        "local_rag.security.document_acl.acl_fields_for_ingest",
        lambda: {"access_mode": "open"},
    )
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
        scope_fields={"project_id": "proj-a", "org_id": "org-a"},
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


def test_scope_fields_raises_when_org_resolution_fails(monkeypatch) -> None:
    manifest = new_project_manifest("proj-a", display_name="Project A")

    def _raise_resolution_error(_project_id: str):
        raise RuntimeError("resolver failed")

    monkeypatch.setattr(
        "local_rag.org.storage.resolve_project_org_context",
        _raise_resolution_error,
    )
    with request_manifest_context(manifest), pytest.raises(RuntimeError, match="resolver failed"):
        scope_fields_for_active_project()


def test_scope_fields_raises_when_project_unlinked(monkeypatch) -> None:
    manifest = new_project_manifest("proj-a", display_name="Project A")
    monkeypatch.setattr(
        "local_rag.org.storage.resolve_project_org_context",
        lambda _project_id: (None, None),
    )
    with request_manifest_context(manifest), pytest.raises(OrgIsolationError, match="not linked"):
        scope_fields_for_active_project()


def test_scope_fields_raises_without_request_manifest_or_org_context() -> None:
    with pytest.raises(OrgIsolationError, match="requires an active project manifest"):
        scope_fields_for_active_project()


def test_scope_fields_fallback_from_active_org_context(monkeypatch) -> None:
    from local_rag.org.context import reset_active_org_id, set_active_org_id

    monkeypatch.setattr(
        "local_rag.project.context.get_active_project_id",
        lambda: "proj-fallback",
    )
    monkeypatch.setattr(
        "local_rag.org.storage.resolve_project_org_context",
        lambda _project_id: ("org-fallback", "node-fallback"),
    )
    token = set_active_org_id("org-fallback")
    try:
        fields = scope_fields_for_active_project()
    finally:
        reset_active_org_id(token)
    assert fields["project_id"] == "proj-fallback"
    assert fields["org_id"] == "org-fallback"
    assert fields["structure_node_id"] == "node-fallback"


def test_chunk_item_to_chroma_meta_includes_manifest_allowed_corpus_tags(monkeypatch) -> None:
    monkeypatch.setattr(
        "local_rag.security.document_acl.acl_fields_for_ingest",
        lambda: {"access_mode": "open"},
    )
    monkeypatch.setattr(
        "local_rag.org.storage.resolve_project_org_context",
        lambda _project_id: ("org-a", "node-1"),
    )
    manifest = new_project_manifest("proj-a", display_name="Project A")
    manifest.corpus = {"allowed_tags": ["region", "classification"]}
    with request_manifest_context(manifest):
        meta = chunk_item_to_chroma_meta(
            {
                "page": 1,
                "total": 1,
                "heading": "",
                "content_hash": "abc",
                "doc_tags": {
                    "region": "EU",
                    "classification": "confidential",
                    "ignored": "x",
                },
            },
            source="policy.pdf",
            file_type="pdf",
            doc_hash="dh1",
            ingested_at="2026-01-01T00:00:00Z",
            chunk_index=0,
        )
    assert meta.get("region") == "EU"
    assert meta.get("classification") == "confidential"
    assert "ignored" not in meta
