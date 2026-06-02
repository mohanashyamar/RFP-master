"""Shared ingest job runner for project-scoped ingest routes."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Callable

from local_rag.logger import log, log_context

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


def _cleanup_staged_files(staged_paths: list[str]) -> None:
    for path_str in staged_paths:
        try:
            Path(path_str).unlink(missing_ok=True)
        except Exception:
            pass


def _run_post_success_hook(
    job: dict,
    lock: threading.Lock,
    on_success: Callable[[], None] | None,
) -> None:
    if on_success is None:
        return
    try:
        on_success()
    except Exception as exc:
        with lock:
            job["logs"].append(f"Post-ingest warning: {exc}")
        log.warning(f"Post-ingest hook failed: {exc}")


def _finalize_ingest_job(
    job: dict,
    lock: threading.Lock,
    final_status: str,
    staged_paths: list[str],
    on_success: Callable[[], None] | None,
) -> None:
    if final_status == "done":
        _cleanup_staged_files(staged_paths)
        _run_post_success_hook(job, lock, on_success)
    with lock:
        if job.get("finished_at") is None:
            job.update(
                running=False,
                status=final_status,
                finished_at=time.time(),
                progress=None,
            )


def _append_stale_ingest_state_warning(
    job: dict,
    result: object,
    project_id: str | None,
) -> None:
    """Surface ingest_state vs empty-index mismatch in the UI job log."""
    unchanged = int(getattr(result, "unchanged", 0) or 0)
    added = int(getattr(result, "added", 0) or 0)
    deleted = int(getattr(result, "deleted", 0) or 0)
    if not project_id or unchanged <= 0 or added > 0 or deleted > 0:
        return
    from local_rag.index.source_catalog import project_indexed_sources

    sources, _ = project_indexed_sources(project_id)
    if sources:
        return
    job["logs"].append(
        "Warning: file(s) were skipped as unchanged (see ingest_state.json) but the vector "
        "index has no chunks. Re-run ingest with “Clean first”, or delete "
        f"projects/{project_id}/ingest_state.json and index again. "
        "Detailed per-file lines are in logs/app.log.",
    )


def _append_ingest_job_log(job: dict, lock: threading.Lock, msg: str) -> None:
    stripped = msg.rstrip()
    if not stripped:
        return
    with lock:
        job["logs"].append(stripped)
    log.info(stripped)


def _apply_merge_env(merge_env: Callable[[dict], None] | None) -> dict[str, str] | None:
    if merge_env is None:
        return None
    original_env = dict(os.environ)
    merged_env = dict(original_env)
    merge_env(merged_env)
    os.environ.clear()
    os.environ.update(merged_env)
    return original_env


def _restore_env(original_env: dict[str, str] | None) -> None:
    if original_env is None:
        return
    os.environ.clear()
    os.environ.update(original_env)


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
):
    """Single kernel entry: ``IngestPipeline.run`` (org guard + running registry)."""
    from local_rag.core.context import RAGContext
    from local_rag.ingest.pipeline import IngestPipeline
    from local_rag.project.loader import load_manifest
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    roots = [Path(r) for r in staging_roots] if staging_roots else None
    if project_id:
        from local_rag.org.context import reset_active_org_id, set_active_org_id
        from local_rag.org.storage import resolve_project_org_context

        org_id, _node_id = resolve_project_org_context(project_id)
        token = None
        if org_id:
            token = set_active_org_id(org_id)
        try:
            manifest = load_manifest(project_id)
            if manifest is None:
                raise FileNotFoundError(f"Project not found: {project_id}")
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
                )
        finally:
            if token is not None:
                reset_active_org_id(token)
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
    )


def run_ingest_job(
    *,
    job: dict,
    lock: threading.Lock,
    staged_paths: list[str],
    clean_first: bool,
    formats: list[str] | None,
    merge_env: Callable[[dict], None],
    on_success: Callable[[], None] | None,
    project_id: str | None,
    phase: str,
    sweep_removed_sources: bool = False,
) -> None:
    with log_context(project_id=project_id, phase=phase):
        with lock:
            job.update(
                running=True,
                status="running",
                logs=[],
                started_at=time.time(),
                finished_at=None,
            )
        original_env = _apply_merge_env(merge_env)
        log.info(
            f"INGEST job started | phase={phase} | clean_first={clean_first} | "
            f"sweep_removed_sources={sweep_removed_sources} | "
            f"files={len(staged_paths)} | formats={','.join(formats) if formats else 'all'}"
        )
        final_status = "error"
        try:
            result = _run_pipeline_sync(
                project_id=project_id,
                staged_paths=staged_paths,
                clean_first=clean_first,
                formats=formats,
                sweep_removed_sources=sweep_removed_sources,
            )
            with lock:
                job["logs"].append(
                    f"Done: +{result.added} -{result.deleted} "
                    f"unchanged={result.unchanged} quarantined={result.quarantined}"
                )
            for err in result.errors:
                _append_ingest_job_log(job, lock, f"ERROR: {err}")
            if result.errors:
                log.error("INGEST job completed with errors")
            else:
                final_status = "done"
                log.info("INGEST job done")
        except Exception as exc:
            with lock:
                job["logs"].append(f"ERROR: {exc}")
            log.error(f"INGEST job exception: {exc}")
        _finalize_ingest_job(job, lock, final_status, staged_paths, on_success)
        _restore_env(original_env)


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
) -> None:
    """Run ingest via ``IngestPipeline.run`` with progress callbacks."""
    from api.ingest_jobs import job_store

    cancel_token = job_store.cancel_token_for(job_namespace)
    with log_context(project_id=project_id, phase=phase):
        with lock:
            job.update(
                running=True,
                status="running",
                logs=[],
                progress={"phase": "init", "completed": 0, "total": 0},
                started_at=time.time(),
                finished_at=None,
            )
        def on_progress(phase_name: str, completed: int, total: int) -> None:
            with lock:
                job["progress"] = {
                    "phase": phase_name,
                    "completed": completed,
                    "total": total,
                }
                job["logs"].append(f"[{phase_name}] {completed}/{total}")

        def on_note(message: str) -> None:
            stripped = message.rstrip()
            if not stripped:
                return
            with lock:
                job["logs"].append(stripped)

        final_status = "error"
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
            )
            with lock:
                job["logs"].append(
                    f"Done: +{result.added} -{result.deleted} "
                    f"unchanged={result.unchanged} quarantined={result.quarantined} "
                    f"bm25_ready={result.bm25_ready}"
                )
                _append_stale_ingest_state_warning(job, result, project_id)
            for err in result.errors:
                with lock:
                    job["logs"].append(f"ERROR: {err}")
            if result.cancelled:
                final_status = "cancelled"
            elif result.errors:
                raise RuntimeError(result.errors[0])
            else:
                final_status = "done"
        except Exception as exc:
            with lock:
                job["logs"].append(f"ERROR: {exc}")
            log.error(f"INGEST in-process failed: {exc}")
        finally:
            job_store.reset_cancel_token(job_namespace)
            with lock:
                job.update(
                    running=False,
                    status=final_status,
                    finished_at=time.time(),
                    progress=None,
                )
        _finalize_ingest_job(job, lock, final_status, staged_paths, on_success)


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
