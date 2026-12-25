"""Central guardrail against automatic model weight downloads.

Driven by ``ALLOW_MODEL_AUTO_DOWNLOAD`` (default ``false``). When automatic
downloads are disabled, Hugging Face / Transformers / Datasets are forced into
offline mode at process startup and every loader passes ``local_files_only=True``.
Missing local weights then fail fast with a clear message (or fall back to a
lightweight path) instead of silently pulling multi-GB weights.
"""

from __future__ import annotations

import os
from pathlib import Path

ALLOW_ENV = "ALLOW_MODEL_AUTO_DOWNLOAD"
_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})

OFFLINE_ENV_VARS: tuple[str, ...] = (
    "HF_HUB_OFFLINE",
    "TRANSFORMERS_OFFLINE",
    "HF_DATASETS_OFFLINE",
)


class ModelDownloadDisabledError(RuntimeError):
    """Raised when a model is not cached locally and automatic downloads are disabled."""


def model_auto_download_allowed() -> bool:
    """Return True only when the operator explicitly opted in to automatic downloads."""
    return os.getenv(ALLOW_ENV, "false").strip().lower() in _TRUE_VALUES


def enforce_model_download_policy() -> bool:
    """Apply offline environment flags at startup. Returns True when downloads are blocked."""
    os.environ.setdefault("DO_NOT_TRACK", "1")
    if model_auto_download_allowed():
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        return False
    for name in OFFLINE_ENV_VARS:
        os.environ[name] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    return True


def local_files_only() -> bool:
    """Value for ``local_files_only`` in Hugging Face / SentenceTransformers loaders."""
    return not model_auto_download_allowed()


def hf_loader_kwargs() -> dict[str, bool]:
    """Keyword arguments for ``from_pretrained``-style loaders."""
    return {"local_files_only": local_files_only()}


def download_disabled_message(model_ref: str) -> str:
    return (
        f"Model '{model_ref}' is not available locally and automatic model downloads are disabled "
        f"({ALLOW_ENV}=false). Pre-download the weights into the local model directory, or set "
        f"{ALLOW_ENV}=true to opt in to automatic downloads."
    )


def _hf_cache_roots() -> list[Path]:
    roots: list[Path] = []
    for name in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        value = os.getenv(name, "").strip()
        if value:
            roots.append(Path(value))
    for name in ("HF_HOME", "TRANSFORMERS_CACHE", "SENTENCE_TRANSFORMERS_HOME"):
        value = os.getenv(name, "").strip()
        if value:
            roots.append(Path(value))
            roots.append(Path(value) / "hub")
    roots.append(Path.home() / ".cache" / "huggingface" / "hub")
    return roots


def _non_empty_dir(path: Path) -> bool:
    try:
        return path.is_dir() and any(path.iterdir())
    except OSError:
        return False


def is_model_cached_locally(model_ref: str) -> bool:
    """True when ``model_ref`` is a populated local directory or HF hub cache entry."""
    ref = (model_ref or "").strip()
    if not ref:
        return False
    if _non_empty_dir(Path(ref)):
        return True
    cache_name = "models--" + ref.replace("/", "--")
    for root in _hf_cache_roots():
        snapshots = root / cache_name / "snapshots"
        try:
            if snapshots.is_dir() and any(_non_empty_dir(p) for p in snapshots.iterdir()):
                return True
        except OSError:
            continue
    return False


def require_local_model(model_ref: str) -> None:
    """Fail fast when downloads are disabled and the model is not cached locally."""
    if model_auto_download_allowed() or is_model_cached_locally(model_ref):
        return
    raise ModelDownloadDisabledError(download_disabled_message(model_ref))


def docling_artifacts_available() -> bool:
    """True when Docling layout/table models are already present on disk."""
    artifacts = os.getenv("DOCLING_ARTIFACTS_PATH", "").strip()
    if artifacts:
        return _non_empty_dir(Path(artifacts))
    for root in _hf_cache_roots():
        try:
            if root.is_dir() and any(root.glob("models--*docling*")):
                return True
        except OSError:
            continue
    return False


def docling_allowed() -> bool:
    """Docling may run only when downloads are allowed or its models are already cached."""
    return model_auto_download_allowed() or docling_artifacts_available()
