"""Unified ingest job completion: audit, finalize, status classification."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from local_rag.logger import log

DIMENSION_MISMATCH_CODE = "DIMENSION_MISMATCH"
_STALE_STATE_WARNING = (
    "Warning: file(s) were skipped as unchanged (ingest state cache exists) but the vector "
    "index has no chunks. Re-run ingest with “Clean first”, or delete the ingest state cache "
    "and index again. Detailed per-file lines are in logs/app.log."
)


@dataclass(frozen=True)
class IngestJobOutcome:
    final_status: str
    result: object | None
    error_code: str | None = None


def resolve_ingest_org_id(project_id: str | None, org_id: str | None) -> str | None:
    """Resolve org for audit/isolation; workspace binding wins when caller omits org_id."""
    resolved = (org_id or "").strip() or None
    if resolved or not project_id:
        return resolved
    from local_rag.org.storage import resolve_project_org_context

    bound_org, _node_id = resolve_project_org_context(project_id)
    return (bound_org or "").strip() or None


def _synthetic_audit_result(*, error: str) -> object:
    from types import SimpleNamespace

    return SimpleNamespace(
        added=0,
        deleted=0,
        unchanged=0,
        failed_file_count=0,
        errors=[error],
        elapsed_ms=0.0,
        bm25_ready=False,
        index_consistent=False,
        file_outcomes=[],
    )


def append_stale_ingest_state_warning(job: dict, result: object, project_id: str | None) -> None:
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
    job["logs"].append(_STALE_STATE_WARNING)


def record_ingest_metrics(result: object | None) -> None:
    if result is None:
        return
    elapsed_ms = float(getattr(result, "elapsed_ms", 0.0) or 0.0)
    if elapsed_ms > 0:
        from local_rag.telemetry.metrics import record_ingest_duration

        record_ingest_duration(elapsed_ms=elapsed_ms)
    added = int(getattr(result, "added", 0) or 0)
    deleted = int(getattr(result, "deleted", 0) or 0)
    if added > 0 or deleted > 0:
        from local_rag.telemetry.metrics import record_ingest_chunk_delta

        record_ingest_chunk_delta(added=added, deleted=deleted)


def save_paused_checkpoint(
    *,
    job: dict,
    job_namespace: str | None,
    job_payload: dict | None,
    org_id: str | None,
    project_id: str | None,
    result: object,
) -> None:
    job_id = str(job.get("job_id") or job.get("id") or "").strip()
    if not job_id:
        return
    remaining = list(getattr(result, "remaining_paths", None) or [])
    if not remaining:
        return
    from api.jobs.ingest_checkpoints import save_ingest_checkpoint

    payload = dict(job_payload or {})
    payload.setdefault("staged_paths", remaining)
    save_ingest_checkpoint(
        job_id,
        namespace=(job_namespace or project_id or "").strip(),
        org_id=org_id,
        project_id=project_id,
        completed_paths=list(getattr(result, "completed_paths", None) or []),
        remaining_paths=remaining,
        payload=payload,
    )


def dispatch_ingest_webhook(
    *,
    webhook_url: str | None,
    job: dict,
    final_status: str,
    result: object | None,
    org_id: str | None,
    project_id: str | None,
) -> None:
    url = (webhook_url or "").strip()
    if not url:
        return
    from api.jobs.ingest_webhooks import enqueue_ingest_webhook

    job_id = str(job.get("job_id") or job.get("id") or "")
    body: dict[str, object] = {
        "event": "ingest_job_complete",
        "job_id": job_id,
        "status": final_status,
        "org_id": org_id,
        "project_id": project_id,
        "added": int(getattr(result, "added", 0) or 0) if result else 0,
        "deleted": int(getattr(result, "deleted", 0) or 0) if result else 0,
        "failed_file_count": int(getattr(result, "failed_file_count", 0) or 0) if result else 0,
    }
    if result is not None and getattr(result, "file_outcomes", None):
        body["file_outcomes"] = list(result.file_outcomes)
    enqueue_ingest_webhook(url=url, body=body, org_id=org_id)


def record_ingest_job_audit(
    *,
    result: object,
    org_id: str | None,
    project_id: str | None,
    job: dict,
    final_status: str,
    clean_first: bool,
) -> None:
    if not org_id or not project_id:
        return
    from local_rag.db.audit import audit_log
    from local_rag.runtime_config.access import active_rag_config

    cfg = active_rag_config()
    job_id = str(job.get("id") or job.get("job_id") or "")
    audit_log(
        action="ingest_job_complete",
        org_id=org_id,
        resource_type="project",
        resource_id=project_id,
        metadata={
            "job_id": job_id,
            "status": final_status,
            "error_code": job.get("error_code"),
            "added": int(getattr(result, "added", 0) or 0),
            "deleted": int(getattr(result, "deleted", 0) or 0),
            "unchanged": int(getattr(result, "unchanged", 0) or 0),
            "failed_file_count": int(getattr(result, "failed_file_count", 0) or 0),
            "error_count": len(getattr(result, "errors", []) or []),
            "elapsed_ms": float(getattr(result, "elapsed_ms", 0.0) or 0.0),
            "bm25_ready": bool(getattr(result, "bm25_ready", False)),
            "index_consistent": bool(getattr(result, "index_consistent", True)),
            "clean_first": clean_first,
            "embedding_model": cfg.models.embedding_model,
            "chunk_size_tokens": cfg.ingest.chunk_size_tokens,
        },
    )


def _failed_staged_keep_set(
    staged_paths: list[str],
    *,
    job: dict,
    result: object | None = None,
) -> set[str]:
    """Identify staged file paths that failed so partial ingests keep them for retry."""
    keep_exact: set[str] = set()
    keep_names: set[str] = set()
    outcomes = getattr(result, "file_outcomes", None) or job.get("file_outcomes") or []
    for entry in outcomes:
        if isinstance(entry, dict) and entry.get("status") == "failed":
            p = str(entry.get("path") or "").strip()
            if p:
                keep_exact.add(p)
                keep_exact.add(str(Path(p).resolve()))
    failed_files = getattr(result, "failed_files", None) or job.get("failed_files") or []
    for item in failed_files:
        name = str(item or "").strip()
        if name:
            keep_exact.add(name)
            keep_names.add(Path(name).name)
    keep: set[str] = set()
    for path_str in staged_paths:
        p = Path(path_str)
        if path_str in keep_exact or str(p.resolve()) in keep_exact or p.name in keep_names:
            keep.add(path_str)
    return keep


def _cleanup_staged_files(
    staged_paths: list[str],
    *,
    keep_paths: set[str] | None = None,
) -> None:
    keep = keep_paths or set()
    for path_str in staged_paths:
        if path_str in keep:
            continue
        try:
            Path(path_str).unlink(missing_ok=True)
        except Exception:
            log.warning("Failed to delete staged file path=%s", path_str, exc_info=True)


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
        log.warning("Post-ingest hook failed: %s", exc)


def finalize_ingest_job(
    job: dict,
    lock: threading.Lock,
    final_status: str,
    staged_paths: list[str],
    on_success: Callable[[], None] | None,
    *,
    result: object | None = None,
) -> None:
    if final_status in {"done", "partial"}:
        keep_paths = (
            _failed_staged_keep_set(staged_paths, job=job, result=result)
            if final_status == "partial"
            else None
        )
        _cleanup_staged_files(staged_paths, keep_paths=keep_paths)
        _run_post_success_hook(job, lock, on_success)
    with lock:
        if job.get("finished_at") is None:
            job.update(
                running=False,
                status=final_status,
                finished_at=time.time(),
                progress=None,
            )


def classify_ingest_exception(exc: BaseException, job: dict, lock: threading.Lock) -> IngestJobOutcome:
    from local_rag.ingest.errors import DimensionMismatch, IngestCancelled, IngestPaused

    if isinstance(exc, IngestCancelled):
        with lock:
            job["logs"].append(f"Cancelled: {exc}")
        return IngestJobOutcome(final_status="cancelled", result=None)
    if isinstance(exc, IngestPaused):
        with lock:
            job["logs"].append(f"Paused: {exc}")
        return IngestJobOutcome(final_status="paused", result=None)
    if isinstance(exc, DimensionMismatch):
        with lock:
            job["logs"].append(f"ERROR: {exc}")
            job["error_code"] = DIMENSION_MISMATCH_CODE
        return IngestJobOutcome(
            final_status="error",
            result=_synthetic_audit_result(error=str(exc)),
            error_code=DIMENSION_MISMATCH_CODE,
        )
    with lock:
        job["logs"].append(f"ERROR: {exc}")
    log.error("INGEST job exception: %s", exc)
    return IngestJobOutcome(
        final_status="error",
        result=_synthetic_audit_result(error=str(exc)),
    )


def _assert_ingest_result_org(result: object, resolved_org: str | None) -> None:
    if resolved_org and getattr(result, "org_id", None) and result.org_id != resolved_org:
        from local_rag.org.isolation import OrgIsolationError

        raise OrgIsolationError(
            f"Ingest result org {result.org_id!r} does not match job org {resolved_org!r}",
        )


def _append_ingest_result_logs(result: object, job: dict, lock: threading.Lock) -> None:
    with lock:
        job["logs"].append(
            f"Done: +{result.added} -{result.deleted} "
            f"unchanged={result.unchanged} quarantined={result.quarantined} "
            f"bm25_ready={result.bm25_ready}"
        )
    for err in getattr(result, "errors", []) or []:
        with lock:
            job["logs"].append(f"ERROR: {err}")


def _resolve_ingest_result_outcome(
    result: object,
    *,
    job: dict,
    raise_on_hard_errors: bool,
) -> IngestJobOutcome:
    if getattr(result, "cancelled", False):
        return IngestJobOutcome(final_status="cancelled", result=result)
    if getattr(result, "paused", False):
        return IngestJobOutcome(final_status="paused", result=result)
    errors = list(getattr(result, "errors", []) or [])
    if errors:
        if int(getattr(result, "added", 0) or 0) > 0 or int(getattr(result, "deleted", 0) or 0) > 0:
            return IngestJobOutcome(final_status="partial", result=result)
        if raise_on_hard_errors:
            raise RuntimeError(errors[0])
        job_id = job.get("id") or job.get("job_id") or "unknown"
        log.error(
            "INGEST job completed with errors job_id=%s error_count=%d",
            job_id,
            len(errors),
        )
        return IngestJobOutcome(final_status="error", result=result)
    job_id = job.get("id") or job.get("job_id") or "unknown"
    log.info("INGEST job done job_id=%s", job_id)
    return IngestJobOutcome(final_status="done", result=result)


def classify_ingest_result(
    result: object,
    *,
    job: dict,
    lock: threading.Lock,
    project_id: str | None,
    org_id: str | None,
    raise_on_hard_errors: bool,
) -> IngestJobOutcome:
    resolved_org = resolve_ingest_org_id(project_id, org_id)
    _assert_ingest_result_org(result, resolved_org)
    _append_ingest_result_logs(result, job, lock)
    append_stale_ingest_state_warning(job, result, project_id)
    return _resolve_ingest_result_outcome(
        result,
        job=job,
        raise_on_hard_errors=raise_on_hard_errors,
    )


def _record_failed_ingest_dlq(
    *,
    job: dict,
    outcome: IngestJobOutcome,
    resolved_org: str,
    project_id: str,
    job_namespace: str | None,
) -> None:
    from api.jobs.ingest_queue import queue_enabled, record_memory_dlq_entry

    if queue_enabled() and os.getenv("REDIS_URL", "").strip():
        return
    job_id = str(job.get("job_id") or job.get("id") or f"inprocess:{job_namespace or project_id}")
    error_text = str(job.get("error_code") or outcome.error_code or "ingest failed")
    record_memory_dlq_entry(
        org_id=resolved_org,
        job_id=job_id,
        namespace=(job_namespace or project_id or "").strip(),
        project_id=project_id,
        error=error_text,
    )


def _record_ingest_completion(
    *,
    job: dict,
    outcome: IngestJobOutcome,
    resolved_org: str | None,
    project_id: str | None,
    clean_first: bool,
    job_namespace: str | None,
    job_payload: dict | None,
    webhook_url: str | None,
) -> None:
    final_status = outcome.final_status
    result = outcome.result
    record_ingest_metrics(result)
    if result is not None and final_status == "paused":
        save_paused_checkpoint(
            job=job,
            job_namespace=job_namespace or project_id,
            job_payload=job_payload,
            org_id=resolved_org,
            project_id=project_id,
            result=result,
        )
    audit_result = result if result is not None else _synthetic_audit_result(error="unknown failure")
    record_ingest_job_audit(
        result=audit_result,
        org_id=resolved_org,
        project_id=project_id,
        job=job,
        final_status=final_status,
        clean_first=clean_first,
    )
    dispatch_ingest_webhook(
        webhook_url=webhook_url,
        job=job,
        final_status=final_status,
        result=result,
        org_id=resolved_org,
        project_id=project_id,
    )
    if final_status == "error" and resolved_org and project_id:
        _record_failed_ingest_dlq(
            job=job,
            outcome=outcome,
            resolved_org=resolved_org,
            project_id=project_id,
            job_namespace=job_namespace,
        )


def finish_ingest_job(
    *,
    job: dict,
    lock: threading.Lock,
    outcome: IngestJobOutcome,
    staged_paths: list[str],
    clean_first: bool,
    on_success: Callable[[], None] | None,
    project_id: str | None,
    org_id: str | None,
    job_namespace: str | None = None,
    job_payload: dict | None = None,
    webhook_url: str | None = None,
    reset_cancel_token: Callable[[], None] | None = None,
) -> None:
    """Record metrics, audit, webhook, finalize staged files, and unregister concurrency."""
    resolved_org = resolve_ingest_org_id(project_id, org_id)
    final_status = outcome.final_status
    try:
        if reset_cancel_token is not None:
            reset_cancel_token()
        _record_ingest_completion(
            job=job,
            outcome=outcome,
            resolved_org=resolved_org,
            project_id=project_id,
            clean_first=clean_first,
            job_namespace=job_namespace,
            job_payload=job_payload,
            webhook_url=webhook_url,
        )
        with lock:
            job.update(
                running=False,
                status=final_status,
                finished_at=time.time(),
                progress=None,
            )
    finally:
        try:
            finalize_ingest_job(
                job,
                lock,
                final_status,
                staged_paths,
                on_success,
                result=outcome.result,
            )
        except Exception:
            log.exception("INGEST finalize failed project_id=%s", project_id)
        if resolved_org and project_id:
            try:
                from api.jobs.ingest_queue import unregister_org_active_job

                unregister_org_active_job(resolved_org, project_id)
            except Exception:
                log.exception(
                    "INGEST unregister org active job failed org=%s project_id=%s",
                    resolved_org,
                    project_id,
                )
