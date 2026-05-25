"""
Shared ingest job runner for product (/api/ingest) and bench (/api/bench/ingest).
"""

from __future__ import annotations

import os
import subprocess
import sys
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


def merge_product_ingest_env(env: dict) -> None:
    from local_rag.project.context import get_active_project_id
    from local_rag.project.loader import load_manifest, manifest_to_env_updates

    project_id = get_active_project_id()
    if project_id:
        manifest = load_manifest(project_id)
        if manifest is not None:
            for key, value in manifest_to_env_updates(manifest).items():
                if key.startswith("INGEST_") or key in INGEST_KEYS:
                    env[key] = value
    for key in INGEST_KEYS:
        if key in os.environ:
            env[key] = os.environ[key]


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
            job.update(running=False, status=final_status, finished_at=time.time())


def merge_bench_ingest_env(env: dict) -> None:
    from local_rag.bench.paths import bench_env_overrides

    env["RFP_BENCH_INGEST"] = "true"
    for key, value in bench_env_overrides().items():
        env[key] = value
    for key in INGEST_KEYS:
        if key in os.environ:
            env[key] = os.environ[key]


def _append_ingest_job_log(job: dict, lock: threading.Lock, msg: str) -> None:
    stripped = msg.rstrip()
    if not stripped:
        return
    with lock:
        job["logs"].append(stripped)
    log.info(stripped)


def _build_ingest_subprocess_env(
    *,
    staged_paths: list[str],
    clean_first: bool,
    formats: list[str] | None,
    merge_env: Callable[[dict], None],
) -> dict[str, str]:
    env = os.environ.copy()
    merge_env(env)
    env["INGEST_FILES"] = ",".join(staged_paths)
    env["INGEST_CLEAN_FIRST"] = "true" if clean_first else "false"
    if formats:
        env["INGEST_FORMATS"] = ",".join(formats)
    else:
        env.pop("INGEST_FORMATS", None)
    src_path = str(ROOT / "src")
    env["PYTHONPATH"] = src_path + os.pathsep + env.get("PYTHONPATH", "")
    return env


def _run_build_db_subprocess(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    script = ROOT / "src" / "local_rag" / "ingest" / "build_db.py"
    return subprocess.run(
        [sys.executable, str(script)],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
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
        log.info(
            f"INGEST job started | phase={phase} | clean_first={clean_first} | "
            f"files={len(staged_paths)} | formats={','.join(formats) if formats else 'all'}"
        )
        exit_code = 1
        try:
            env = _build_ingest_subprocess_env(
                staged_paths=staged_paths,
                clean_first=clean_first,
                formats=formats,
                merge_env=merge_env,
            )
            proc = _run_build_db_subprocess(env)
            exit_code = proc.returncode
            for line in (proc.stdout or "").splitlines():
                _append_ingest_job_log(job, lock, line)
            for line in (proc.stderr or "").splitlines():
                if line.strip():
                    _append_ingest_job_log(job, lock, line)
        except Exception as exc:
            with lock:
                job["logs"].append(f"ERROR: {exc}")
            log.error(f"INGEST job exception: {exc}")

        final_status = "done" if exit_code == 0 else "error"
        if final_status == "done":
            log.info("INGEST job done")
        else:
            log.error(f"INGEST job failed | exit_code={exit_code}")
        _finalize_ingest_job(job, lock, final_status, staged_paths, on_success)


async def _run_inprocess_pipeline(
    *,
    project_id: str | None,
    staged_paths: list[str],
    clean_first: bool,
    formats: list[str] | None,
    on_progress: Callable[[str, int, int], None],
):
    from local_rag.ingest.pipeline import IngestPipeline
    from local_rag.project.loader import apply_project, load_manifest

    if project_id:
        manifest = load_manifest(project_id)
        if manifest is not None:
            apply_project(manifest)
    pipeline = IngestPipeline.from_env()
    result = await pipeline.run_async(
        staged_paths,
        clean_first=clean_first,
        formats=formats,
        on_progress=on_progress,
    )
    return result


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
) -> None:
    """Run ingest via ``IngestPipeline.run_async`` with progress callbacks."""
    import asyncio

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

        async def _execute() -> None:
            result = await _run_inprocess_pipeline(
                project_id=project_id,
                staged_paths=staged_paths,
                clean_first=clean_first,
                formats=formats,
                on_progress=on_progress,
            )
            with lock:
                job["logs"].append(
                    f"Done: +{result.added} -{result.deleted} "
                    f"unchanged={result.unchanged} quarantined={result.quarantined}"
                )
            if result.errors:
                for err in result.errors:
                    with lock:
                        job["logs"].append(f"ERROR: {err}")
                raise RuntimeError(result.errors[0])

        final_status = "error"
        try:
            asyncio.run(_execute())
            final_status = "done"
        except Exception as exc:
            with lock:
                job["logs"].append(f"ERROR: {exc}")
            log.error(f"INGEST in-process failed: {exc}")
        finally:
            with lock:
                job.update(running=False, status=final_status, finished_at=time.time())
        _finalize_ingest_job(job, lock, final_status, staged_paths, on_success)


def list_ingest_files(
    uploads_dir: Path,
    *,
    indexed_sources: dict[str, dict] | None = None,
    indexed_hashes: set[str] | None = None,
) -> dict:
    from local_rag.index.source_catalog import list_upload_catalog

    return list_upload_catalog(
        uploads_dir,
        indexed_sources=indexed_sources,
        indexed_hashes=indexed_hashes,
    )
