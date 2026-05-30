"""Pluggable BM25 corpus storage backends."""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from local_rag.index.bm25_store import _load_from_json_corpus, _bm25_paths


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
        path.write_text(epoch, encoding="utf-8")

    def read_epoch(self, db_path: Path) -> str:
        path = db_path / ".kb_epoch"
        try:
            return path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""


class RedisBm25Store(Bm25Store):
    """Optional: BM25 epoch in Redis; corpus still on filesystem unless object store configured."""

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
        except Exception:
            pass

    def read_epoch(self, db_path: Path) -> str:
        try:
            value = self._client().get(self._key(db_path))
            if value:
                return str(value).strip()
        except Exception:
            pass
        return FilesystemBm25Store().read_epoch(db_path)


class ObjectStoreBm25Store(Bm25Store):
    """Publish/read bm25_corpus.json via S3-compatible object storage."""

    def __init__(self, bucket: str, prefix: str = "bm25") -> None:
        self._bucket = bucket
        self._prefix = prefix.rstrip("/")

    def _object_key(self, db_path: Path) -> str:
        org_key = db_path.name or "default"
        return f"{self._prefix}/{org_key}/bm25_corpus.json"

    def _local_cache(self, db_path: Path) -> Path:
        cache = db_path / ".bm25_cache"
        cache.mkdir(parents=True, exist_ok=True)
        return cache / "bm25_corpus.json"

    def load_payload(self, db_path: Path) -> dict[str, Any] | None:
        local = self._local_cache(db_path)
        if not local.is_file():
            self._download(db_path, local)
        if not local.is_file():
            return FilesystemBm25Store().load_payload(db_path)
        return _load_from_json_corpus(local, db_path=db_path)

    def publish_epoch(self, db_path: Path, epoch: str) -> None:
        FilesystemBm25Store().publish_epoch(db_path, epoch)
        json_path, _ = _bm25_paths(db_path)
        if json_path.is_file():
            self._upload(db_path, json_path)

    def read_epoch(self, db_path: Path) -> str:
        redis_url = os.getenv("REDIS_URL", "").strip()
        if redis_url:
            return RedisBm25Store(redis_url).read_epoch(db_path)
        return FilesystemBm25Store().read_epoch(db_path)

    def _upload(self, db_path: Path, source: Path) -> None:
        endpoint = os.getenv("BM25_OBJECT_STORE_ENDPOINT", "").strip()
        if not endpoint:
            return
        try:
            import boto3

            client = boto3.client(
                "s3",
                endpoint_url=endpoint or None,
                aws_access_key_id=os.getenv("BM25_OBJECT_STORE_ACCESS_KEY", "") or None,
                aws_secret_access_key=os.getenv("BM25_OBJECT_STORE_SECRET_KEY", "") or None,
            )
            client.upload_file(str(source), self._bucket, self._object_key(db_path))
        except Exception:
            pass

    def _download(self, db_path: Path, dest: Path) -> None:
        endpoint = os.getenv("BM25_OBJECT_STORE_ENDPOINT", "").strip()
        if not endpoint:
            return
        try:
            import boto3

            client = boto3.client(
                "s3",
                endpoint_url=endpoint or None,
                aws_access_key_id=os.getenv("BM25_OBJECT_STORE_ACCESS_KEY", "") or None,
                aws_secret_access_key=os.getenv("BM25_OBJECT_STORE_SECRET_KEY", "") or None,
            )
            client.download_file(self._bucket, self._object_key(db_path), str(dest))
        except Exception:
            pass


def resolve_bm25_store() -> Bm25Store:
    bucket = os.getenv("BM25_OBJECT_STORE_BUCKET", "").strip()
    if bucket:
        return ObjectStoreBm25Store(bucket=bucket)
    redis_url = os.getenv("REDIS_URL", "").strip()
    if redis_url and os.getenv("BM25_EPOCH_REDIS", "").strip().lower() in {"1", "true", "yes"}:
        return RedisBm25Store(redis_url)
    return FilesystemBm25Store()
