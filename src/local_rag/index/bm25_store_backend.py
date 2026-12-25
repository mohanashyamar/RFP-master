"""Pluggable BM25 corpus storage backends."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from local_rag.index.bm25_store import _load_from_json_corpus, _bm25_paths
from local_rag.logger import log


class Bm25Store(ABC):
    """Load BM25 sidecar payload for an org vector path."""

    @abstractmethod
    def load_payload(self, db_path: Path) -> dict[str, Any] | None:
        ...

    @abstractmethod
    def publish_epoch(self, db_path: Path, epoch: str) -> None:
        ...

    @abstractmethod
    def read_epoch(self, db_path: Path) -> str:
        ...


class FilesystemBm25Store(Bm25Store):
    """Default: read bm25_corpus.json from local/shared filesystem."""

    def load_payload(self, db_path: Path) -> dict[str, Any] | None:
        json_path, _ = _bm25_paths(db_path)
        return _load_from_json_corpus(json_path, db_path=db_path)

    def publish_epoch(self, db_path: Path, epoch: str) -> None:
        path = db_path / ".kb_epoch"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".kb_epoch.{os.getpid()}.tmp")
        try:
            tmp.write_text(epoch, encoding="utf-8")
            os.replace(tmp, path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    def read_epoch(self, db_path: Path) -> str:
        path = db_path / ".kb_epoch"
        try:
            return path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""


class RedisBm25Store(Bm25Store):
    """Optional: BM25 epoch in Redis; corpus remains on filesystem."""

    def __init__(self, redis_url: str) -> None:
        self._redis_url = redis_url

    def _client(self):
        import redis

        return redis.from_url(self._redis_url, decode_responses=True)

    def _key(self, db_path: Path) -> str:
        return f"bm25:epoch:{db_path.resolve()}"

    def load_payload(self, db_path: Path) -> dict[str, Any] | None:
        return FilesystemBm25Store().load_payload(db_path)

    def publish_epoch(self, db_path: Path, epoch: str) -> None:
        FilesystemBm25Store().publish_epoch(db_path, epoch)
        try:
            self._client().set(self._key(db_path), epoch)
        except Exception as exc:
            log.warning("[bm25] Redis epoch publish failed: %s", exc)

    def read_epoch(self, db_path: Path) -> str:
        try:
            value = self._client().get(self._key(db_path))
            if value:
                return str(value).strip()
        except Exception as exc:
            log.warning("[bm25] Redis epoch read failed: %s", exc)
        return FilesystemBm25Store().read_epoch(db_path)


def resolve_bm25_store() -> Bm25Store:
    redis_url = os.getenv("REDIS_URL", "").strip()
    if redis_url and os.getenv("BM25_EPOCH_REDIS", "").strip().lower() in {"1", "true", "yes"}:
        return RedisBm25Store(redis_url)
    return FilesystemBm25Store()
