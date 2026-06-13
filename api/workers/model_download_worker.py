"""Async catalog download orchestration — storage and HF fetch run on the BGE model-server."""

from __future__ import annotations

import asyncio
import os
from typing import Any

from api.services.model_download_client import (
    fetch_remote_download_progress,
    remote_download_running,
    start_remote_download,
)
from local_rag.db.model_catalog_store import get_catalog_row_by_id, set_catalog_status, update_download_progress
from local_rag.db.model_catalog_types import ModelCatalogError, ModelStatus
from local_rag.logger import log

_active_tasks: dict[str, asyncio.Task[Any]] = {}
_POLL_INTERVAL_SECONDS = 1.0


async def run_model_download(model_id: str) -> None:
    row = await asyncio.to_thread(get_catalog_row_by_id, model_id)
    if row is None:
        raise ModelCatalogError(f"Unknown catalog model id {model_id!r}.")
    if not row.local_dir:
        raise ModelCatalogError(f"Model {row.repo_id!r} has no local_dir; cannot download.")
    await asyncio.to_thread(
        set_catalog_status,
        model_id,
        ModelStatus.DOWNLOADING,
        download_pct=0,
        error_message=None,
    )
    log.info(
        "Model download delegated to model-server id=%s repo_id=%s local_dir=%s",
        model_id,
        row.repo_id,
        row.local_dir,
    )
    try:
        started = await asyncio.to_thread(
            start_remote_download,
            model_id=model_id,
            repo_id=row.repo_id,
            local_dir=row.local_dir,
        )
        if not started:
            log.info("Model download already running on model-server id=%s", model_id)
        while True:
            progress = await asyncio.to_thread(fetch_remote_download_progress, model_id)
            await asyncio.to_thread(update_download_progress, model_id, progress.download_pct)
            if progress.status == "completed":
                await asyncio.to_thread(
                    set_catalog_status,
                    model_id,
                    ModelStatus.ACTIVE,
                    download_pct=100,
                    error_message=None,
                )
                log.info("Model download completed id=%s repo_id=%s", model_id, row.repo_id)
                break
            if progress.status == "failed":
                message = (progress.error_message or "Model download failed on model-server.")[:2000]
                await asyncio.to_thread(
                    set_catalog_status,
                    model_id,
                    ModelStatus.FAILED,
                    error_message=message,
                )
                raise ModelCatalogError(message)
            await asyncio.sleep(_POLL_INTERVAL_SECONDS)
    except Exception as exc:
        if not isinstance(exc, ModelCatalogError):
            message = str(exc)[:2000]
            await asyncio.to_thread(
                set_catalog_status,
                model_id,
                ModelStatus.FAILED,
                error_message=message,
            )
            log.error("Model download failed id=%s repo_id=%s error=%s", model_id, row.repo_id, message)
        raise
    finally:
        _active_tasks.pop(model_id, None)


def _log_download_task_result(task: asyncio.Task[Any]) -> None:
    try:
        task.result()
    except asyncio.CancelledError:
        log.warning("Model download task cancelled name=%s", task.get_name())
    except Exception as exc:
        log.error("Model download task failed name=%s error=%s", task.get_name(), exc)


def enqueue_model_download(model_id: str) -> None:
    existing = _active_tasks.get(model_id)
    if existing is not None and not existing.done():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        log.warning("No running event loop; model download not enqueued id=%s", model_id)
        return
    task = loop.create_task(run_model_download(model_id), name=f"model-download-{model_id}")
    task.add_done_callback(_log_download_task_result)
    _active_tasks[model_id] = task


def is_download_running(model_id: str) -> bool:
    task = _active_tasks.get(model_id)
    if task is not None and not task.done():
        return True
    if not (os.getenv("MODEL_SERVER_EMBED_URL") or os.getenv("MODEL_SERVER_DOWNLOAD_URL")):
        return False
    try:
        return remote_download_running(model_id)
    except Exception:
        return False
