"""Unit tests for vector migration orchestration."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from unittest.mock import AsyncMock, patch

from api.services.vector_migration import VectorDatabaseMigrator
from api.services.vector_migration_state import MigrationProgress, get_progress, put_progress


class _StubEngine:
    def __init__(self, *, count: int = 2, ready: bool = True) -> None:
        self._count = count
        self._ready = ready
        self.upsert_calls = 0

    def is_ready(self) -> bool:
        return self._ready

    def count(self, collection_name: str, org_id: str) -> int:
        return self._count

    def create_collection(self, collection_name: str, dimension: int) -> bool:
        return True

    def upsert(
        self,
        collection_name: str,
        vectors: list[list[float]],
        documents: list[str],
        payloads: list[dict],
    ) -> int:
        self.upsert_calls += 1
        return len(vectors)

    def query(
        self,
        collection_name: str,
        vector: list[float],
        top_k: int,
        org_id: str,
        filter_dict: dict,
    ) -> list[dict]:
        return [{
            "id": "c1",
            "document": "hello",
            "score": 0.9,
            "payload": {"org_id": org_id, "chunk_id": "c1"},
        }]

    def iter_batches(self, collection_name: str, org_id: str, batch_size: int = 2000):
        yield (
            ["c1", "c2"],
            [[0.1, 0.2], [0.2, 0.3]],
            ["a", "b"],
            [
                {"chunk_id": "c1", "org_id": org_id},
                {"chunk_id": "c2", "org_id": org_id},
            ],
        )


def test_migrator_verifies_and_completes(monkeypatch):
    import asyncio

    source = _StubEngine(count=2)
    target = _StubEngine(count=2)
    migrator = VectorDatabaseMigrator(
        job_id="job-1",
        org_id="org-a",
        source_backend="chroma",
        target_backend="pgvector",
        collection_name="demo_kb",
        batch_size=100,
    )
    monkeypatch.setattr(
        migrator,
        "_source_engine",
        lambda: source,
    )
    monkeypatch.setattr(
        migrator,
        "_target_engine",
        lambda: target,
    )
    monkeypatch.setattr(
        migrator,
        "_activate_target",
        AsyncMock(),
    )
    with patch("api.services.vector_migration.upsert_vector_backend_config"):
        with patch("api.services.vector_migration_lock.acquire_org_migration_lock", return_value=object()):
            with patch("api.services.vector_migration_lock.release_org_migration_lock"):
                result = asyncio.run(migrator.run())
    assert result.status == "COMPLETE"
    assert target.upsert_calls == 1


def test_migration_progress_store_roundtrip():
    progress = MigrationProgress(
        job_id="job-x",
        org_id="org-a",
        source_backend="chroma",
        target_backend="pgvector",
        collection_name="demo_kb",
        total_chunks=10,
        processed_chunks=4,
        status="MIGRATING",
        started_at=1.0,
    )
    put_progress(progress)
    stored = get_progress("job-x")
    assert stored is not None
    assert stored["processed_chunks"] == 4
    assert stored["percentage"] == 40.0
