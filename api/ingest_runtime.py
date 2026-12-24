"""Shared ingest job runner for project-scoped ingest routes."""

from __future__ import annotations

import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from dataclasses import dataclass
from typing import Callable, Iterator

from local_rag.logger import log, log_context, log_request_id

ROOT = Path(__file__).resolve().parent.parent

INGEST_KEYS = (
    "INGEST_CORPUS_TAGS",
    "INGEST_ENRICH_METADATA",
    "INGEST_PDF_TABLE_MODE",
    "INGEST_EXCEL_MARKDOWN_MODE",
    "INGEST_CHUNK_SIZE_TOKENS",
    "INGEST_CHUNK_OVERLAP_TOKENS",
    "INGEST_MIN_CHUNK_CHARS",
    "INGEST_PARENT_CHILD_ROLLUP",
    "INGEST_ANCHOR_COLUMN",
    "INGEST_ANCHOR_COLUMN_INDEX",
)


def new_job_state() -> dict:
    return {
        "running": False,
        "status": "idle",
        "logs": [],
        "progress": None,
        "started_at": None,
        "finished_at": None,
    }


@contextmanager
def _ingest_log_trace(trace_id: str | None, job: dict) -> Iterator[None]:
    """Bind request_id for background ingest (HTTP correlation_id or job_id fallback)."""
    effective = (trace_id or "").strip()
    if not effective:
        job_id = job.get("job_id")
        if isinstance(job_id, str) and job_id.strip():
            effective = job_id.strip()
    token = log_request_id.set(effective) if effective else None
    try:
        yield
    finally:
        if token is not None:
            log_request_id.reset(token)


_MANIFEST_ENV_KEYS = frozenset({
    "COLLECTION_NAME",
    "KNOWLEDGE_BASE_PATH",
    "EMBEDDING_MODEL",
    "RERANKER_MODEL",
    "EMBEDDING_SERVER_URL",
    "RERANKER_SERVER_URL",
})


def _attach_model_server_urls(updates: dict, manifest) -> None:
    from local_rag.models.routing import resolve_embedding_server_url, resolve_reranker_server_url

    embed_model = str(
        updates.get("EMBEDDING_MODEL", "") or manifest.embedding.get("model", "") or ""
    ).strip()
    rerank_model = str(
        updates.get("RERANKER_MODEL", "")
        or (manifest.retrieval.get("rerank") or {}).get("model", "")
        or ""
    ).strip()
    if embed_model:
        embed_url = resolve_embedding_server_url(embed_model)
        if embed_url:
            updates["EMBEDDING_SERVER_URL"] = embed_url
    if rerank_model:
        rerank_url = resolve_reranker_server_url(rerank_model)
        if rerank_url:
            updates["RERANKER_SERVER_URL"] = rerank_url


def _copy_manifest_updates_to_env(env: dict, updates: dict) -> None:
    for key, value in updates.items():
        if key.startswith("INGEST_") or key in INGEST_KEYS or key in _MANIFEST_ENV_KEYS:
            env[key] = value
    for key in INGEST_KEYS:
        if key in os.environ:
            env[key] = os.environ[key]


def merge_manifest_ingest_env(env: dict, project_id: str | None = None) -> None:
    """Apply project manifest ingest keys to a subprocess env."""
    from local_rag.project.loader import load_manifest, manifest_to_env_updates

    if not project_id:
        return
    manifest = load_manifest(project_id)
    if manifest is None:
        return
    updates = manifest_to_env_updates(manifest)
    _attach_model_server_urls(updates, manifest)
    _copy_manifest_updates_to_env(env, updates)


def merge_product_ingest_env(env: dict, project_id: str | None = None) -> None:
    """Backward-compatible alias for queue worker."""
    merge_manifest_ingest_env(env, project_id)


def _append_ingest_job_log(job: dict, lock: threading.Lock, msg: str) -> None:
    stripped = msg.rstrip()
    if not stripped:
        return
    with lock:
        job["logs"].append(stripped)
    log.debug(stripped)


@dataclass(frozen=True)
class IngestJobRequest:
    job: dict
    lock: threading.Lock
    staged_paths: list[str]
    clean_first: bool
    formats: list[str] | None
    on_success: Callable[[], None] | None
    project_id: str | None
    phase: str
    sweep_removed_sources: bool = False
    org_id: str | None = None
    cancel_token: object | None = None
    trace_id: str | None = None
    job_namespace: str | None = None
    job_payload: dict | None = None
    webhook_url: str | None = None
    merge_env: Callable[[dict], None] | None = None


def _resolve_staging_roots(
    project_id: str | None,
    staging_roots: list[str] | None,
) -> list[Path] | None:
    roots = [Path(r) for r in staging_roots] if staging_roots else None
    if project_id and roots is None:
        from local_rag.project.context import project_uploads_dir

        uploads = project_uploads_dir(project_id).resolve()
        if uploads.is_dir():
            roots = [uploads]
    return roots


def _run_pipeline_for_project(
    *,
    project_id: str,
    staged_paths: list[str],
    clean_first: bool,
    formats: list[str] | None,
    on_progress: Callable[[str, int, int], None] | None,
    on_note: Callable[[str], None] | None,
    sweep_removed_sources: bool,
    roots: list[Path] | None,
    cancel_token: object | None,
    org_id: str | None,
    dry_run: bool,
):
    from local_rag.core.context import RAGContext
    from local_rag.ingest.pipeline import IngestPipeline
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.org.storage import resolve_project_org_context
    from local_rag.project.loader import load_manifest
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    resolved_org = (org_id or "").strip() or None
    if not resolved_org:
        resolved_org, _node_id = resolve_project_org_context(project_id)
    token = set_active_org_id(resolved_org) if resolved_org else None
    try:
        manifest = load_manifest(project_id)
        if manifest is None:
            raise FileNotFoundError(f"Project not found: {project_id}")
        if resolved_org:
            from local_rag.org.runtime import manifest_with_resolved_index
            from local_rag.project.manifest import ProjectManifest

            if isinstance(manifest, ProjectManifest):
                manifest = manifest_with_resolved_index(manifest, resolved_org)
        snapshot = RuntimeSnapshot.from_manifest(manifest)
        manifest_dict = manifest.to_dict()
        ctx = RAGContext.for_snapshot(snapshot, manifest_dict)
        with project_runtime_scope(manifest, snapshot):
            pipeline = IngestPipeline.from_context(ctx)
            return pipeline.run(
                staged_paths,
                clean_first=clean_first,
                formats=formats,
                on_progress=on_progress,
                on_note=on_note,
                sweep_removed_sources=sweep_removed_sources,
                staging_roots=roots,
                cancel_token=cancel_token,
                dry_run=dry_run,
            )
    finally:
        if token is not None:
            reset_active_org_id(token)


def _run_pipeline_sync(
    *,
    project_id: str | None,
    staged_paths: list[str],
    clean_first: bool,
    formats: list[str] | None,
    on_progress: Callable[[str, int, int], None] | None = None,
    on_note: Callable[[str], None] | None = None,
    sweep_removed_sources: bool = False,
    staging_roots: list[str] | None = None,
    cancel_token=None,
    org_id: str | None = None,
    dry_run: bool = False,
):
    """Single kernel entry: ``IngestPipeline.run`` (org guard + running registry)."""
    from local_rag.ingest.pipeline import IngestPipeline

    roots = _resolve_staging_roots(project_id, staging_roots)
    if project_id:
        return _run_pipeline_for_project(
            project_id=project_id,
            staged_paths=staged_paths,
            clean_first=clean_first,
            formats=formats,
            on_progress=on_progress,
            on_note=on_note,
            sweep_removed_sources=sweep_removed_sources,
            roots=roots,
            cancel_token=cancel_token,
            org_id=org_id,
            dry_run=dry_run,
        )
    pipeline = IngestPipeline.from_env()
    return pipeline.run(
        staged_paths,
        clean_first=clean_first,
        formats=formats,
        on_progress=on_progress,
        on_note=on_note,
        sweep_removed_sources=sweep_removed_sources,
        staging_roots=roots,
        cancel_token=cancel_token,
        dry_run=dry_run,
    )


def run_ingest_job(request: IngestJobRequest) -> None:
    from api.ingest.job_lifecycle import (
        classify_ingest_exception,
        classify_ingest_result,
        finish_ingest_job,
    )
    from api.ingest_job_logging import ingest_job_log_capture, ingest_job_progress_callbacks

    _ = request.merge_env  # legacy hook; config is applied via RAGContext in _run_pipeline_sync
    on_progress, on_note = ingest_job_progress_callbacks(request.job, request.lock)
    with _ingest_log_trace(request.trace_id, request.job):
        with log_context(project_id=request.project_id, phase=request.phase):
            with ingest_job_log_capture(request.job, request.lock):
                with request.lock:
                    request.job.update(
                        running=True,
                        status="running",
                        logs=[],
                        progress={"phase": "init", "completed": 0, "total": 0},
                        started_at=time.time(),
                        finished_at=None,
                    )
                log.info(
                    "INGEST job started | phase=%s | clean_first=%s | "
                    "sweep_removed_sources=%s | files=%d | formats=%s",
                    request.phase,
                    request.clean_first,
                    request.sweep_removed_sources,
                    len(request.staged_paths),
                    ",".join(request.formats) if request.formats else "all",
                )
                outcome = None
                try:
                    result = _run_pipeline_sync(
                        project_id=request.project_id,
                        staged_paths=request.staged_paths,
                        clean_first=request.clean_first,
                        formats=request.formats,
                        on_progress=on_progress,
                        on_note=on_note,
                        sweep_removed_sources=request.sweep_removed_sources,
                        org_id=request.org_id,
                        cancel_token=request.cancel_token,
                    )
                    outcome = classify_ingest_result(
                        result,
                        job=request.job,
                        lock=request.lock,
                        project_id=request.project_id,
                        org_id=request.org_id,
                        raise_on_hard_errors=False,
                    )
                except Exception as exc:
                    outcome = classify_ingest_exception(exc, request.job, request.lock)
                finally:
                    if outcome is None:
                        outcome = classify_ingest_exception(
                            RuntimeError("ingest failed"),
                            request.job,
                            request.lock,
                        )
                    finish_ingest_job(
                        job=request.job,
                        lock=request.lock,
                        outcome=outcome,
                        staged_paths=request.staged_paths,
                        clean_first=request.clean_first,
                        on_success=request.on_success,
                        project_id=request.project_id,
                        org_id=request.org_id,
                        job_namespace=request.job_namespace or request.project_id,
                        job_payload=request.job_payload,
                        webhook_url=request.webhook_url,
                    )


def run_ingest_job_inprocess(
    *,
    job: dict,
    lock: threading.Lock,
    staged_paths: list[str],
    clean_first: bool,
    formats: list[str] | None,
    on_success: Callable[[], None] | None,
    project_id: str | None,
    phase: str,
    job_namespace: str = "product",
    sweep_removed_sources: bool = False,
    org_id: str | None = None,
    trace_id: str | None = None,
) -> None:
    """Run ingest via ``IngestPipeline.run`` with progress callbacks."""
    from api.ingest.job_lifecycle import (
        classify_ingest_exception,
        classify_ingest_result,
        finish_ingest_job,
    )
    from api.ingest_job_logging import ingest_job_log_capture, ingest_job_progress_callbacks
    from api.ingest_jobs import job_store

    cancel_token = job_store.cancel_token_for(job_namespace)
    on_progress, on_note = ingest_job_progress_callbacks(job, lock)
    with _ingest_log_trace(trace_id, job):
        with log_context(project_id=project_id, phase=phase):
            with ingest_job_log_capture(job, lock):
                with lock:
                    job.update(
                        running=True,
                        status="running",
                        logs=[],
                        progress={"phase": "init", "completed": 0, "total": 0},
                        started_at=time.time(),
                        finished_at=None,
                    )
                outcome = None
                try:
                    result = _run_pipeline_sync(
                        project_id=project_id,
                        staged_paths=staged_paths,
                        clean_first=clean_first,
                        formats=formats,
                        on_progress=on_progress,
                        on_note=on_note,
                        sweep_removed_sources=sweep_removed_sources,
                        cancel_token=cancel_token,
                        org_id=org_id,
                    )
                    outcome = classify_ingest_result(
                        result,
                        job=job,
                        lock=lock,
                        project_id=project_id,
                        org_id=org_id,
                        raise_on_hard_errors=True,
                    )
                except Exception as exc:
                    outcome = classify_ingest_exception(exc, job, lock)
                finally:
                    if outcome is None:
                        outcome = classify_ingest_exception(RuntimeError("ingest failed"), job, lock)
                    with lock:
                        webhook_url = job.get("webhook_url")
                        job_payload = job.get("job_payload")
                    finish_ingest_job(
                        job=job,
                        lock=lock,
                        outcome=outcome,
                        staged_paths=staged_paths,
                        clean_first=clean_first,
                        on_success=on_success,
                        project_id=project_id,
                        org_id=org_id,
                        job_namespace=job_namespace,
                        reset_cancel_token=lambda: job_store.reset_cancel_token(job_namespace),
                        job_payload=job_payload if isinstance(job_payload, dict) else None,
                        webhook_url=str(webhook_url).strip() if webhook_url else None,
                    )


def list_ingest_files(
    uploads_dir: Path,
    *,
    project_id: str | None = None,
    indexed_sources: dict[str, dict] | None = None,
    indexed_hashes: set[str] | None = None,
) -> dict:
    from local_rag.index.source_catalog import list_upload_catalog, project_indexed_sources

    if indexed_sources is None and project_id:
        indexed_sources, indexed_hashes = project_indexed_sources(project_id)
    return list_upload_catalog(
        uploads_dir,
        indexed_sources=indexed_sources,
        indexed_hashes=indexed_hashes,
    )
