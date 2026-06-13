"""Tests for canonical chunk metadata schema and index filters."""

from __future__ import annotations

import pytest

from local_rag.index.chunk_schema import (
    ALLOWED_META_KEYS,
    REQUIRED_META_KEYS,
    coerce_metadata_row,
    validate_index_metadata,
)
from local_rag.index.filters import build_index_filter
from local_rag.index.filters_pgvector import translate_index_filter_to_sql
from local_rag.index.filters_qdrant import translate_index_filter_to_qdrant


def test_coerce_metadata_row_strips_none_and_stringifies() -> None:
    row = coerce_metadata_row({
        "source": "doc.pdf",
        "page": 1,
        "team": None,
        "tags": ["a", "b"],
    })
    assert row["source"] == "doc.pdf"
    assert row["page"] == 1
    assert "team" not in row
    assert row["tags"] == "['a', 'b']"


def test_validate_index_metadata_requires_core_keys() -> None:
    errors = validate_index_metadata({"source": "x.pdf"})
    assert any("doc_hash" in message for message in errors)


def test_allowed_meta_keys_include_acl_and_pii() -> None:
    assert "access_mode" in ALLOWED_META_KEYS
    assert "pii_detected" in ALLOWED_META_KEYS
    assert "source" in REQUIRED_META_KEYS


def test_build_index_filter_custom_corpus_tag_from_manifest(monkeypatch) -> None:
    from local_rag.project.manifest import new_project_manifest
    from local_rag.runtime_config.state import request_manifest_context

    manifest = new_project_manifest("proj-a", display_name="Project A")
    manifest.corpus = {"allowed_tags": ["region"]}
    with request_manifest_context(manifest):
        ast = build_index_filter(
            org_id="org-1",
            project_scope="proj-a",
            filter_corpus_tags={"region": "EU"},
        )
    assert ast is not None
    serialized = str(ast)
    assert "region" in serialized
    assert "EU" in serialized


def test_build_index_filter_and_pgvector_sql() -> None:
    ast = build_index_filter(org_id="org-1", project_scope="proposals", filter_team="legal")
    sql, params = translate_index_filter_to_sql(ast)
    assert "c.org_id" in sql
    assert "c.project_id" in sql
    assert "metadata->>" in sql
    assert "org-1" in params
    assert "proposals" in params
    assert "legal" in params


def test_build_index_filter_qdrant_translation() -> None:
    pytest.importorskip("qdrant_client")
    ast = build_index_filter(project_scope=["a", "b"], filter_source="doc.pdf")
    q_filter = translate_index_filter_to_qdrant(ast)
    assert q_filter is not None


def test_build_index_filter_qdrant_includes_org_id() -> None:
    pytest.importorskip("qdrant_client")
    ast = build_index_filter(org_id="org-a", project_scope="lib-1", require_org_id=True)
    q_filter = translate_index_filter_to_qdrant(ast)
    assert q_filter is not None

    def _collect_field_keys(filter_obj: object) -> list[str]:
        keys: list[str] = []
        must = getattr(filter_obj, "must", None) or []
        for item in must:
            key = getattr(item, "key", None)
            if key is not None:
                keys.append(str(key))
                continue
            nested_must = getattr(item, "must", None)
            if nested_must:
                keys.extend(_collect_field_keys(item))
        return keys

    field_keys = _collect_field_keys(q_filter)
    assert "org_id" in field_keys
    assert "project_id" in field_keys


def test_build_index_filter_require_org_id_strict() -> None:
    from local_rag.index.filters import ORG_ID_REQUIRED_MSG
    from local_rag.org.isolation import OrgIsolationError

    with pytest.raises(OrgIsolationError, match=ORG_ID_REQUIRED_MSG):
        build_index_filter(project_scope="lib-a", require_org_id=True)
