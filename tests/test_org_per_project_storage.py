"""Per-project org storage and Chroma client wiring."""

from __future__ import annotations

import pytest

from local_rag.org.storage import project_index_block
from local_rag.vectorstore.cache import snapshot_cache_key_from_snapshot
from local_rag.runtime_config.snapshot import RuntimeSnapshot


def test_project_index_block_shape() -> None:
    block = project_index_block("akamai", "contracts")
    assert block["tenant"] == "akamai"
    assert block["database"] == "akamai_db"
    assert block["collection"] == "contracts_kb"
    assert "bm25" in block["bm25_path"]
    assert block["path"] == "projects/_workspace/orgs/akamai/vector_db"


def test_snapshot_cache_key_includes_tenant_database() -> None:
    snap_a = RuntimeSnapshot.from_values({
        "CHROMA_TENANT": "org-a",
        "CHROMA_DATABASE": "org-a_db",
        "VECTOR_DB_PATH": "projects/_workspace/orgs/org-a/vector_db",
        "COLLECTION_NAME": "p1_kb",
        "EMBEDDING_MODEL": "m1",
    })
    snap_b = RuntimeSnapshot.from_values({
        "CHROMA_TENANT": "org-b",
        "CHROMA_DATABASE": "org-b_db",
        "VECTOR_DB_PATH": "projects/_workspace/orgs/org-b/vector_db",
        "COLLECTION_NAME": "p1_kb",
        "EMBEDDING_MODEL": "m1",
    })
    assert snapshot_cache_key_from_snapshot(snap_a) != snapshot_cache_key_from_snapshot(snap_b)


def test_create_chroma_client_passes_tenant_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    captured: dict[str, str] = {}

    class FakeHttpClient:
        def __init__(self, **kwargs: object) -> None:
            captured.update({k: str(v) for k, v in kwargs.items()})

    import local_rag.vectorstore.chroma_client as mod

    monkeypatch.setattr(mod.chromadb, "HttpClient", FakeHttpClient)
    monkeypatch.setattr(mod, "provision_org_chroma", lambda *_args, **_kwargs: None)
    mod.create_chroma_client(tenant="t1", database="db1")
    assert captured.get("tenant") == "t1"
    assert captured.get("database") == "db1"
