"""Unit tests for vector engine abstraction."""

from __future__ import annotations

import pytest

from local_rag.index.engines._helpers import merge_org_filter, require_non_empty_org_id
from local_rag.index.registry import resolve_backend_name
from local_rag.index.vector_engine import get_vector_engine, resolve_active_vector_backend
from local_rag.org.isolation import OrgIsolationError


def test_resolve_active_vector_backend_defaults_pgvector(monkeypatch):
    monkeypatch.delenv("ACTIVE_VECTOR_BACKEND", raising=False)
    assert resolve_active_vector_backend(None) == "pgvector"


def test_resolve_active_vector_backend_env_override(monkeypatch):
    monkeypatch.setenv("ACTIVE_VECTOR_BACKEND", "chroma")
    assert resolve_active_vector_backend(None) == "chroma"


def test_merge_org_filter_injects_org_id():
    merged = merge_org_filter("org-a", {"source": {"$eq": "doc.pdf"}})
    assert merged == {
        "$and": [
            {"source": {"$eq": "doc.pdf"}},
            {"org_id": {"$eq": "org-a"}},
        ],
    }


def test_require_non_empty_org_id_rejects_blank():
    with pytest.raises(OrgIsolationError):
        require_non_empty_org_id("", operation="test")


def test_get_vector_engine_returns_pgvector():
    engine = get_vector_engine("pgvector")
    assert engine.__class__.__name__ == "PgVectorEngine"


def test_get_vector_engine_returns_chroma_with_org():
    engine = get_vector_engine("chroma", org_id="org-a")
    assert engine.__class__.__name__ == "ChromaEngine"


def test_registry_defaults_to_pgvector_without_manifest_backend(monkeypatch):
    monkeypatch.delenv("ACTIVE_VECTOR_BACKEND", raising=False)
    assert resolve_backend_name(None) == "pgvector"
    assert resolve_backend_name({}) == "pgvector"
