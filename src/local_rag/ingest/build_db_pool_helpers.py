"""Worker-pool timeout, cleanup, and error-recording helpers for staged file ingest."""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from local_rag.ingest.source_key import ingest_source_key
from local_rag.logger import log


def parse_file_timeout_seconds() -> float:
    raw = os.getenv("INGEST_PARSE_FILE_TIMEOUT_SECONDS", "300").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 300.0


def terminate_pool_processes(executor: ProcessPoolExecutor) -> None:
    """Terminate live child worker processes on cancel, pause, or parse timeout."""
    procs = getattr(executor, "_processes", None)
    if not isinstance(procs, dict):
        return
    for proc in list(procs.values()):
        try:
            if proc.is_alive():
                proc.terminate()
        except Exception:
            pass


def record_parse_worker_failure(
    stats: Any,
    filepath: Path,
    worker_error: BaseException,
    ctx: Any,
    record_outcome_fn,
) -> None:
    source_key = ingest_source_key(
        filepath,
        staging_roots=ctx.staging_roots,
        project_id=ctx.hash_tracker.project_id,
    )
    message = f"{source_key}: {worker_error}"
    log.error("  Worker failed for %s", message, exc_info=True)
    stats.errors.append(message)
    stats.failed_files.append(source_key)
    ctx.hash_tracker.remove_keys({source_key})
    record_outcome_fn(
        stats,
        path=str(filepath),
        status="failed",
        error=message,
    )
    from local_rag.telemetry.metrics import record_ingest_parse_failure

    record_ingest_parse_failure()
