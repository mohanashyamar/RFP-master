"""Unit tests for Postgres store layer helpers (no live DB required)."""

from __future__ import annotations

import json

import pytest

from local_rag.security.api_key_hash import hash_api_key_secret
from local_rag.security.api_key_registry import authenticate_api_key_with_registry
from local_rag.db.workspace_persist import manifest_to_slim_dict
from local_rag.workspace.schema import OrganizationRecord, StructureNode, WorkspaceManifest


def test_hash_api_key_secret_is_stable() -> None:
    assert hash_api_key_secret("my-secret") == hash_api_key_secret("my-secret")
    assert hash_api_key_secret("my-secret") != hash_api_key_secret("other")


def test_authenticate_with_hashed_registry() -> None:
    secret = "tenant-key-abc"
    registry = {hash_api_key_secret(secret): frozenset({"org-a"})}
    auth = authenticate_api_key_with_registry(secret, registry=registry)
    assert auth is not None
    assert auth.org_scope == frozenset({"org-a"})
    assert authenticate_api_key_with_registry("wrong", registry=registry) is None


def test_manifest_to_slim_dict_omits_nodes_and_stale() -> None:
    manifest = WorkspaceManifest(
        schema_version=3,
        organizations=[OrganizationRecord(id="org-a", display_name="A")],
        nodes=[
            StructureNode(
                id="n1",
                type="organization",
                display_name="Root",
                org_id="org-a",
            )
        ],
        metadata_stale_projects=["proj-1"],
    )
    slim = manifest_to_slim_dict(manifest)
    assert "metadata_stale_projects" not in slim
    structure = slim.get("structure") or {}
    assert "nodes" not in structure


def test_api_key_cache_invalidation(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.security import api_key_cache

    calls = {"n": 0}

    def _loader() -> dict[str, frozenset[str]]:
        calls["n"] += 1
        return {"hash": frozenset({"org-x"})}

    monkeypatch.setenv("API_KEY_CACHE_TTL_SECONDS", "60")
    api_key_cache.invalidate_api_key_cache()
    first = api_key_cache.load_cached_postgres_api_keys(_loader)
    second = api_key_cache.load_cached_postgres_api_keys(_loader)
    assert first == second
    assert calls["n"] == 1
    api_key_cache.invalidate_api_key_cache()
    api_key_cache.load_cached_postgres_api_keys(_loader)
    assert calls["n"] == 2


def test_list_projects_uses_postgres_store(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.project import loader

    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")

    class _FakeStore:
        def list_ids(self) -> list[str]:
            return ["alpha", "beta"]

    monkeypatch.setattr(
        "local_rag.project.store.resolve_project_store",
        lambda: _FakeStore(),
    )
    assert loader.list_projects() == ["alpha", "beta"]
