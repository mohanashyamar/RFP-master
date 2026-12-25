"""Catalog model downloads — weights are stored under MODELS_ROOT on this container."""

from __future__ import annotations

import os
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path

from catalog_paths import catalog_storage_path, resolve_catalog_dir
from tqdm.auto import tqdm

_IGNORE_PATTERNS = ["*.msgpack", "flax_model*", "tf_model*", "**/onnx/**"]


@dataclass
class DownloadJob:
    model_id: str
    repo_id: str
    local_dir: str
    pct: int = 0
    status: str = "pending"
    error_message: str | None = None


_jobs: dict[str, DownloadJob] = {}
_jobs_lock = threading.Lock()


def configure_hf_cache_env() -> None:
    root = (os.getenv("MODELS_ROOT") or "/models").strip().rstrip("/") or "/models"
    os.environ.setdefault("MODELS_ROOT", root)
    os.environ["HF_HOME"] = f"{root}/.hf_cache"
    # Never flip the hub back online here; offline flags are governed by the download policy.


def _make_tqdm_class(job: DownloadJob) -> type[tqdm]:
    class JobProgressTqdm(tqdm):
        def update(self, n: float = 1) -> bool | None:
            result = super().update(n)
            total = self.total or 0
            if total > 0:
                job.pct = min(int(self.n / total * 100), 99)
            return result

    return JobProgressTqdm


def _run_snapshot_download(job: DownloadJob) -> None:
    from common import download_disabled_message, model_auto_download_allowed

    if not model_auto_download_allowed():
        raise RuntimeError(download_disabled_message(job.repo_id))
    configure_hf_cache_env()
    os.makedirs(job.local_dir, exist_ok=True)
    from huggingface_hub import snapshot_download

    snapshot_download(
        repo_id=job.repo_id,
        local_dir=job.local_dir,
        local_dir_use_symlinks=False,
        ignore_patterns=_IGNORE_PATTERNS,
        tqdm_class=_make_tqdm_class(job),
    )


def _download_thread(job: DownloadJob) -> None:
    job.status = "running"
    job.pct = 0
    try:
        _run_snapshot_download(job)
        job.pct = 100
        job.status = "completed"
    except Exception as exc:
        job.status = "failed"
        job.error_message = str(exc)[:2000]


def _hf_offline() -> bool:
    from common import model_auto_download_allowed

    if not model_auto_download_allowed():
        return True
    return os.getenv("HF_HUB_OFFLINE", "").strip().lower() in {"1", "true", "yes"}


def _weights_present(path: Path) -> bool:
    return path.is_dir() and any(path.iterdir())


def ensure_local_weights(model_id: str, model_class: str) -> str:
    """Return a local weights directory, downloading the hub model when it is missing."""
    mid = (model_id or "").strip()
    if not mid:
        raise ValueError("model_id is required.")
    from common import resolve_local_model_ref

    resolved = resolve_local_model_ref(mid)
    resolved_path = Path(resolved)
    if resolved_path.is_dir() and _weights_present(resolved_path):
        return str(resolved_path)
    hub_id = resolved if "/" in resolved and not resolved.startswith("/") else mid
    target = catalog_storage_path(hub_id, model_class)
    if _weights_present(target):
        return str(target)
    if _hf_offline():
        from common import download_disabled_message, model_auto_download_allowed

        if not model_auto_download_allowed():
            raise RuntimeError(download_disabled_message(hub_id))
        raise RuntimeError(f"Model weights for '{hub_id}' are not present and Hub download is offline.")
    job = DownloadJob(model_id=hub_id, repo_id=hub_id, local_dir=str(target))
    _run_snapshot_download(job)
    if not _weights_present(target):
        raise RuntimeError(f"Model weights for '{hub_id}' were not downloaded.")
    return str(target)


def start_catalog_download(model_id: str, repo_id: str, local_dir: str) -> bool:
    """Start a background download. Returns False if one is already active for model_id."""
    from common import download_disabled_message, model_auto_download_allowed

    if not model_auto_download_allowed():
        raise RuntimeError(download_disabled_message(repo_id or model_id))
    mid = model_id.strip()
    repo = repo_id.strip()
    target = str(resolve_catalog_dir(local_dir))
    if not mid or not repo:
        raise ValueError("model_id and repo_id are required.")
    with _jobs_lock:
        existing = _jobs.get(mid)
        if existing is not None and existing.status in {"pending", "running"}:
            return False
        job = DownloadJob(model_id=mid, repo_id=repo, local_dir=target)
        _jobs[mid] = job
    thread = threading.Thread(
        target=_download_thread,
        args=(job,),
        name=f"catalog-download-{mid}",
        daemon=True,
    )
    thread.start()
    return True


def get_catalog_download_progress(model_id: str) -> DownloadJob | None:
    with _jobs_lock:
        job = _jobs.get(model_id.strip())
        if job is None:
            return None
        return DownloadJob(
            model_id=job.model_id,
            repo_id=job.repo_id,
            local_dir=job.local_dir,
            pct=job.pct,
            status=job.status,
            error_message=job.error_message,
        )


def is_catalog_download_running(model_id: str) -> bool:
    job = get_catalog_download_progress(model_id)
    return job is not None and job.status in {"pending", "running"}


def delete_catalog_storage(model_id: str, model_class: str) -> None:
    target = catalog_storage_path(model_id, model_class)
    if target.is_dir():
        shutil.rmtree(target)


def remove_catalog_model_dir(path: Path) -> None:
    if not path.is_dir():
        return
    shutil.rmtree(path)
