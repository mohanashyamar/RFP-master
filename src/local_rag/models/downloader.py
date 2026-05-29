"""Download HuggingFace models into ``models/local/``."""

from __future__ import annotations

import hashlib
from pathlib import Path

from local_rag.models.local_registry import register_model
from local_rag.models.paths import model_local_dir


def download_model(model_id: str, *, revision: str | None = None) -> Path:
    """Download ``model_id`` from the HuggingFace Hub into the managed local folder."""
    from huggingface_hub import snapshot_download

    target = model_local_dir(model_id)
    target.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        repo_id=model_id,
        local_dir=str(target),
        local_dir_use_symlinks=False,
        revision=revision,
    )
    import shutil
    cache_dir = target / ".cache"
    if cache_dir.is_dir():
        shutil.rmtree(cache_dir)
    digest = _folder_sha256(target)
    register_model(model_id, target, sha256=digest)
    from local_rag.compatibility.stacks import clear_compatibility_caches

    clear_compatibility_caches()
    return target


def uninstall_model(model_id: str) -> bool:
    """Remove a downloaded model from ``models/local/``."""
    from local_rag.models.local_registry import uninstall_model as _uninstall

    return _uninstall(model_id)


def _folder_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS":
            digest.update(path.read_bytes())
    return digest.hexdigest()
