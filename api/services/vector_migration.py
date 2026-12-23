"""Live vector database migration worker."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from api.services.vector_migration_state import MigrationProgress, put_progress, put_progress_async
from local_rag.db.vector_backend_config_store import upsert_vector_backend_config
from local_rag.index.vector_engine import VectorEngine, get_vector_engine, resolve_active_vector_backend
from local_rag.logger import log
from local_rag.org.isolation import require_org_id
from local_rag.org_registry import get_org_registry
from local_rag.project.loader import load_manifest, save_manifest
from local_rag.workspace.org import project_ids_for_org


def _migration_batch_size() -> int:
    import os

    raw = os.getenv("MIGRATION_BATCH_SIZE", "2000").strip()
    try:
        return max(100, min(int(raw), 10_000))
    except ValueError:
        return 2000


def resolve_org_collection_name(org_id: str) -> str:
    """Resolve primary collection name for an org from project manifests."""
    import os

    for project_id in project_ids_for_org(org_id):
        manifest = load_manifest(project_id)
        if manifest is None:
            continue
        index = manifest.index if isinstance(manifest.index, dict) else {}
        collection = str(index.get("collection") or "").strip()
        if collection:
            return collection
    default_name = os.getenv("COLLECTION_NAME", "smartd_kb").strip()
    return default_name or "smartd_kb"


def resolve_org_source_backend(org_id: str) -> str:
    from local_rag.db.vector_backend_config_store import resolve_org_vector_backend

    org_backend = resolve_org_vector_backend(org_id)
    if org_backend:
        return org_backend
    for project_id in project_ids_for_org(org_id):
        manifest = load_manifest(project_id)
        if manifest is None:
            continue
        index = manifest.index if isinstance(manifest.index, dict) else {}
        backend = index.get("backend")
        if backend:
            return str(backend).strip().lower()
    return resolve_active_vector_backend(None, org_id=org_id)


def _next_migration_batch(batch_iter: Any) -> tuple[list[str], list[list[float]], list[str], list[dict[str, Any]]] | None:
    try:
        return next(batch_iter)
    except StopIteration:
        return None


class VectorDatabaseMigrator:
    """Paginated, org-scoped migrator with integrity verification before activation."""

    def __init__(
        self,
        *,
        job_id: str,
        org_id: str,
        source_backend: str,
        target_backend: str,
        collection_name: str,
        batch_size: int | None = None,
    ) -> None:
        self.job_id = job_id
        self.org_id = require_org_id(org_id)
        self.source_backend = source_backend.strip().lower()
        self.target_backend = target_backend.strip().lower()
        self.collection_name = collection_name.strip()
        self.batch_size = batch_size or _migration_batch_size()
        self._progress = MigrationProgress(
            job_id=job_id,
            org_id=self.org_id,
            source_backend=self.source_backend,
            target_backend=self.target_backend,
            collection_name=self.collection_name,
            started_at=time.time(),
        )

    async def _emit(self, **updates: Any) -> None:
        for key, value in updates.items():
            setattr(self._progress, key, value)
        await put_progress_async(self._progress)

    def _source_engine(self) -> VectorEngine:
        return get_vector_engine(self.source_backend, org_id=self.org_id)

    def _target_engine(self) -> VectorEngine:
        return get_vector_engine(self.target_backend, org_id=self.org_id)

    async def run(self) -> MigrationProgress:
        log.info(
            "[vector_migration] start job_id=%s org_id=%s source=%s target=%s collection=%s",
            self.job_id,
            self.org_id,
            self.source_backend,
            self.target_backend,
            self.collection_name,
        )
        from api.services.vector_migration_lock import (
            acquire_org_migration_lock,
            release_org_migration_lock,
        )

        lock_conn = None
        try:
            lock_conn = acquire_org_migration_lock(self.org_id)
        except RuntimeError as exc:
            await self._emit(status="FAILED", error=str(exc), finished_at=time.time())
            return self._progress
        upsert_vector_backend_config(
            org_id=self.org_id,
            backend=self.source_backend,
            status="MIGRATING",
            job_id=self.job_id,
        )
        await self._emit(status="MIGRATING")
        try:
            source = self._source_engine()
            target = self._target_engine()
            if not source.is_ready():
                raise RuntimeError(f"Source backend not ready: {self.source_backend}")
            if not target.is_ready():
                raise RuntimeError(f"Target backend not ready: {self.target_backend}")
            total = await asyncio.to_thread(
                source.count,
                self.collection_name,
                self.org_id,
            )
            await self._emit(total_chunks=total, processed_chunks=0)
            dimension: int | None = None
            processed = 0
            batch_iter = iter(
                source.iter_batches(
                    self.collection_name,
                    self.org_id,
                    self.batch_size,
                )
            )
            while True:
                batch = await asyncio.to_thread(_next_migration_batch, batch_iter)
                if batch is None:
                    break
                _, vectors, documents, payloads = batch
                if not vectors:
                    continue
                if dimension is None:
                    dimension = len(vectors[0])
                    await asyncio.to_thread(
                        target.create_collection,
                        self.collection_name,
                        dimension,
                    )
                written = await asyncio.to_thread(
                    target.upsert,
                    self.collection_name,
                    vectors,
                    documents,
                    payloads,
                )
                processed += written
                await self._emit(processed_chunks=processed)
            if dimension is None and total == 0:
                dimension = 768
                await asyncio.to_thread(
                    target.create_collection,
                    self.collection_name,
                    dimension,
                )
            await self._emit(status="VERIFYING")
            passed, detail = await self._verify_integrity(source, target, dimension)
            if not passed:
                raise RuntimeError(detail)
            await self._activate_target()
            await self._emit(status="COMPLETE", finished_at=time.time(), error=None)
            upsert_vector_backend_config(
                org_id=self.org_id,
                backend=self.target_backend,
                status="COMPLETE",
                job_id=self.job_id,
                migrated_at=datetime.now(timezone.utc),
            )
            from api.services.vector_db_catalog_service import sync_org_backend_with_catalog

            sync_org_backend_with_catalog(self.org_id, self.target_backend)
            log.info("[vector_migration] complete job_id=%s org_id=%s", self.job_id, self.org_id)
            return self._progress
        except Exception as exc:
            detail = str(exc)
            log.error(
                "[vector_migration] failed job_id=%s org_id=%s error=%s",
                self.job_id,
                self.org_id,
                detail,
            )
            await self._emit(status="FAILED", error=detail, finished_at=time.time())
            upsert_vector_backend_config(
                org_id=self.org_id,
                backend=self.source_backend,
                status="FAILED",
                job_id=self.job_id,
                error=detail,
            )
            return self._progress
        finally:
            release_org_migration_lock(lock_conn, self.org_id)

    async def _verify_integrity(
        self,
        source: VectorEngine,
        target: VectorEngine,
        dimension: int | None,
    ) -> tuple[bool, str]:
        source_count = await asyncio.to_thread(
            source.count,
            self.collection_name,
            self.org_id,
        )
        target_count = await asyncio.to_thread(
            target.count,
            self.collection_name,
            self.org_id,
        )
        if source_count != target_count:
            return False, f"Count mismatch: source={source_count}, target={target_count}"
        if dimension is not None and dimension <= 0:
            return False, f"Invalid dimension: {dimension}"
        if source_count > 0 and dimension is not None:
            probe_vector = [0.0] * dimension
            hits = await asyncio.to_thread(
                target.query,
                self.collection_name,
                probe_vector,
                1,
                self.org_id,
                {},
            )
            if not hits:
                return False, "Target query returned no rows after migration"
            sample_org = str((hits[0].get("payload") or {}).get("org_id") or "")
            if sample_org != self.org_id:
                return False, f"Org isolation check failed: expected {self.org_id}, got {sample_org}"
        return True, ""

    async def _activate_target(self) -> None:
        await asyncio.to_thread(self._activate_target_sync)

    def _activate_target_sync(self) -> None:
        self._write_manifest_backends(self.target_backend)
        try:
            self._rebuild_bm25_sidecars()
        except Exception:
            self._write_manifest_backends(self.source_backend)
            raise
        upsert_vector_backend_config(
            org_id=self.org_id,
            backend=self.target_backend,
            status="COMPLETE",
            migrated_at=datetime.now(timezone.utc),
        )
        from api.services.vector_db_catalog_service import sync_org_backend_with_catalog

        sync_org_backend_with_catalog(self.org_id, self.target_backend)
        get_org_registry().stop_org(self.org_id)

    def _write_manifest_backends(self, backend: str) -> None:
        for project_id in project_ids_for_org(self.org_id):
            manifest = load_manifest(project_id)
            if manifest is None:
                continue
            index = dict(manifest.index or {})
            index["backend"] = backend
            manifest.index = index
            save_manifest(manifest)
            log.info(
                "[vector_migration] manifest updated project_id=%s backend=%s",
                project_id,
                backend,
            )

    def _rebuild_bm25_sidecars(self) -> None:
        from local_rag.index.bm25_store import rebuild_bm25_from_dense_store
        from local_rag.index.dense.factory import resolve_runtime_dense_store
        from local_rag.org.storage import project_bm25_path
        from local_rag.project_scope import project_runtime_scope

        for project_id in project_ids_for_org(self.org_id):
            manifest = load_manifest(project_id)
            if manifest is None:
                continue
            with project_runtime_scope(project_id):
                try:
                    store = resolve_runtime_dense_store()
                    bm25_path = project_bm25_path(self.org_id, project_id)
                    rebuild_bm25_from_dense_store(
                        store,
                        db_path=bm25_path,
                        org_id=self.org_id,
                    )
                    log.info(
                        "[vector_migration] bm25 rebuilt project_id=%s path=%s",
                        project_id,
                        bm25_path,
                    )
                except Exception as exc:
                    log.error(
                        "[vector_migration] bm25 rebuild failed project_id=%s error=%s",
                        project_id,
                        exc,
                    )
                    raise RuntimeError(
                        f"BM25 rebuild failed for project {project_id}."
                    ) from exc


def start_migration_job(
    *,
    org_id: str,
    target_backend: str,
    collection_name: str | None = None,
) -> str:
    """Create migration job id and persist initial config row."""
    job_id = uuid.uuid4().hex
    source_backend = resolve_org_source_backend(org_id)
    collection = (collection_name or resolve_org_collection_name(org_id)).strip()
    upsert_vector_backend_config(
        org_id=org_id,
        backend=source_backend,
        status="PENDING",
        job_id=job_id,
    )
    put_progress(MigrationProgress(
        job_id=job_id,
        org_id=org_id,
        source_backend=source_backend,
        target_backend=target_backend.strip().lower(),
        collection_name=collection,
        status="PENDING",
        started_at=time.time(),
    ))
    return job_id


def activate_backend_direct(
    *,
    org_id: str,
    target_backend: str,
) -> None:
    """Activate a backend immediately with no data migration (empty org / first-time selection)."""
    from api.services.vector_db_catalog_service import sync_org_backend_with_catalog

    target = target_backend.strip().lower()
    for project_id in project_ids_for_org(org_id):
        manifest = load_manifest(project_id)
        if manifest is None:
            continue
        index = dict(manifest.index or {})
        index["backend"] = target
        manifest.index = index
        save_manifest(manifest)
    upsert_vector_backend_config(
        org_id=org_id,
        backend=target,
        status="COMPLETE",
        migrated_at=datetime.now(timezone.utc),
    )
    sync_org_backend_with_catalog(org_id, target)
    get_org_registry().stop_org(org_id)
    log.info("[vector_migration] direct activation org_id=%s backend=%s", org_id, target)
