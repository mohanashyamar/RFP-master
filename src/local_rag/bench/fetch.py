"""Download the public SciFact release and, with explicit opt-in, model weights."""

from __future__ import annotations

import hashlib
import os
import zipfile
from pathlib import Path
from urllib.request import urlretrieve

from local_rag.bench.dataset import SCIFACT_LICENSE, default_cache_dir, repo_root
from local_rag.runtime.model_download_guard import (
    download_disabled_message,
    is_model_cached_locally,
    model_auto_download_allowed,
)

EMBEDDING_MODEL = "BAAI/bge-m3"
RERANKER_MODEL = "BAAI/bge-reranker-base"


def scifact_dir(cache_dir: Path | None = None) -> Path:
    return (cache_dir or default_cache_dir()) / "scifact"


def _md5(path: Path) -> str:
    # BEIR publishes an MD5 digest for the SciFact zip. This checks archive
    # integrity against that published value; it is not a security control.
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_scifact(*, cache_dir: Path | None = None, offline: bool = False) -> Path:
    dest = scifact_dir(cache_dir)
    marker = dest / "corpus.jsonl"
    if marker.is_file() and (dest / "qrels" / "test.tsv").is_file():
        return dest
    if offline:
        raise FileNotFoundError(
            f"SciFact is not cached at {dest}. Run: python -m local_rag.bench fetch-dataset"
        )
    cache = dest.parent
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / "scifact.zip"
    url = SCIFACT_LICENSE["download"]
    urlretrieve(url, archive)
    expected = SCIFACT_LICENSE["md5"]
    actual = _md5(archive)
    if actual != expected:
        archive.unlink(missing_ok=True)
        raise RuntimeError(f"SciFact zip MD5 mismatch: expected {expected}, got {actual}")
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(cache)
    if not marker.is_file():
        nested = cache / "scifact"
        if nested.is_dir() and (nested / "corpus.jsonl").is_file():
            return nested
        raise FileNotFoundError(f"SciFact extract did not produce {marker}")
    return dest


def models_root() -> Path:
    raw = os.getenv("MODELS_ROOT", "").strip()
    if raw:
        return Path(raw)
    return repo_root() / "models"


def embedding_dir() -> Path:
    return models_root() / "embedding" / "BAAI__bge-m3"


def reranker_dir() -> Path:
    return models_root() / "reranking" / "BAAI__bge-reranker-base"


def model_weights_present(model_id: str) -> bool:
    if model_id == EMBEDDING_MODEL and embedding_dir().is_dir() and any(embedding_dir().iterdir()):
        return True
    if model_id == RERANKER_MODEL and reranker_dir().is_dir() and any(reranker_dir().iterdir()):
        return True
    return is_model_cached_locally(model_id)


def require_local_models(*, need_reranker: bool) -> None:
    missing: list[str] = []
    if not model_weights_present(EMBEDDING_MODEL):
        missing.append(EMBEDDING_MODEL)
    if need_reranker and not model_weights_present(RERANKER_MODEL):
        missing.append(RERANKER_MODEL)
    if not missing:
        return
    joined = ", ".join(missing)
    raise RuntimeError(
        download_disabled_message(joined)
        + " Manual opt-in: python -m local_rag.bench fetch-models --allow-download"
    )


def fetch_models(*, allow_download: bool) -> dict[str, str]:
    if not allow_download and not model_auto_download_allowed():
        require_local_models(need_reranker=True)
        return {
            EMBEDDING_MODEL: str(embedding_dir()),
            RERANKER_MODEL: str(reranker_dir()),
        }
    if not allow_download:
        require_local_models(need_reranker=True)
    from huggingface_hub import snapshot_download

    targets = {
        EMBEDDING_MODEL: embedding_dir(),
        RERANKER_MODEL: reranker_dir(),
    }
    written: dict[str, str] = {}
    for model_id, dest in targets.items():
        dest.mkdir(parents=True, exist_ok=True)
        snapshot_download(repo_id=model_id, local_dir=str(dest), local_dir_use_symlinks=False)
        written[model_id] = str(dest)
    return written
