"""Pluggable object storage for BM25 sidecar files (local filesystem or S3/MinIO)."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path

from local_rag.org.storage import project_bm25_path
from local_rag.logger import log

BM25_JSON_NAME = "bm25_corpus.json"
BM25_HMAC_NAME = "bm25_index.hmac"
BM25_STORAGE_DEFAULT_PREFIX = "bm25/"


def bm25_storage_backend_name() -> str:
    return (os.getenv("BM25_STORAGE_BACKEND", "local") or "local").strip().lower()


def parse_org_project_from_bm25_path(db_path: Path) -> tuple[str, str] | None:
    """Parse ``org_id`` and ``project_id`` from ``.../orgs/{org}/bm25/{project}``."""
    normalized = db_path.resolve().as_posix()
    marker = "/orgs/"
    if marker not in normalized:
        return None
    tail = normalized.split(marker, 1)[1]
    segments = [segment for segment in tail.split("/") if segment]
    if len(segments) < 3 or segments[1] != "bm25":
        return None
    return segments[0], segments[2]


def resolve_bm25_storage_scope(db_path: Path) -> tuple[str, str] | None:
    parsed = parse_org_project_from_bm25_path(db_path)
    if parsed is not None:
        return parsed
    if bm25_storage_backend_name() == "local":
        return None
    from local_rag.org.context import get_active_org_id
    from local_rag.project.context import get_active_project_id

    org_id = (get_active_org_id() or "").strip()
    project_id = (get_active_project_id() or "").strip()
    if org_id and project_id:
        return org_id, project_id
    return None


class BM25StorageBackend(ABC):
    @abstractmethod
    def read(self, org_id: str, project_id: str, object_name: str) -> bytes | None:
        ...

    @abstractmethod
    def write(self, org_id: str, project_id: str, object_name: str, data: bytes) -> None:
        ...

    @abstractmethod
    def delete(self, org_id: str, project_id: str, object_name: str) -> None:
        ...


class LocalFilesystemBM25Backend(BM25StorageBackend):
    def _object_path(self, org_id: str, project_id: str, object_name: str) -> Path:
        return project_bm25_path(org_id, project_id) / object_name

    def read(self, org_id: str, project_id: str, object_name: str) -> bytes | None:
        path = self._object_path(org_id, project_id, object_name)
        if not path.is_file():
            return None
        return path.read_bytes()

    def write(self, org_id: str, project_id: str, object_name: str, data: bytes) -> None:
        path = self._object_path(org_id, project_id, object_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def delete(self, org_id: str, project_id: str, object_name: str) -> None:
        self._object_path(org_id, project_id, object_name).unlink(missing_ok=True)


class S3BM25StorageBackend(BM25StorageBackend):
    def __init__(self) -> None:
        bucket = os.getenv("BM25_BUCKET_NAME", "").strip()
        if not bucket:
            raise RuntimeError("BM25_BUCKET_NAME is required when BM25_STORAGE_BACKEND=s3")
        self._bucket = bucket

    def _client(self):
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError(
                "boto3 is required for BM25 S3 storage (pip install local-rag[s3])",
            ) from exc
        endpoint = (
            os.getenv("AWS_ENDPOINT_URL", "").strip()
            or os.getenv("S3_ENDPOINT_URL", "").strip()
        )
        if endpoint:
            return boto3.client("s3", endpoint_url=endpoint)
        return boto3.client("s3")

    def _object_key(self, org_id: str, project_id: str, object_name: str) -> str:
        prefix = os.getenv("BM25_PREFIX", BM25_STORAGE_DEFAULT_PREFIX).strip()
        if prefix and not prefix.endswith("/"):
            prefix = f"{prefix}/"
        return f"{prefix}{org_id}/{project_id}/{object_name}"

    def read(self, org_id: str, project_id: str, object_name: str) -> bytes | None:
        key = self._object_key(org_id, project_id, object_name)
        client = self._client()
        try:
            response = client.get_object(Bucket=self._bucket, Key=key)
        except Exception as exc:
            code = getattr(getattr(exc, "response", None) or {}, "get", lambda _k, _d="": _d)(
                "Error",
                {},
            ).get("Code", "")
            if code in {"NoSuchKey", "404", "NotFound", "NoSuchBucket"}:
                return None
            if type(exc).__name__ in {"NoSuchKey", "NoSuchBucket"}:
                return None
            raise
        body = response.get("Body")
        if body is None:
            return None
        return body.read()

    def write(self, org_id: str, project_id: str, object_name: str, data: bytes) -> None:
        client = self._client()
        client.put_object(
            Bucket=self._bucket,
            Key=self._object_key(org_id, project_id, object_name),
            Body=data,
        )

    def delete(self, org_id: str, project_id: str, object_name: str) -> None:
        client = self._client()
        client.delete_object(
            Bucket=self._bucket,
            Key=self._object_key(org_id, project_id, object_name),
        )


def resolve_bm25_object_storage() -> BM25StorageBackend:
    backend = bm25_storage_backend_name()
    if backend == "local":
        return LocalFilesystemBM25Backend()
    if backend == "s3":
        return S3BM25StorageBackend()
    if backend == "gcs":
        raise NotImplementedError("BM25 GCS storage is not implemented; use BM25_STORAGE_BACKEND=s3")
    raise ValueError(f"Unsupported BM25_STORAGE_BACKEND: {backend!r}")


def _read_local_sidecar(db_path: Path) -> tuple[str, str] | None:
    json_path = db_path / BM25_JSON_NAME
    hmac_path = db_path / BM25_HMAC_NAME
    if not json_path.is_file() or not hmac_path.is_file():
        return None
    return (
        json_path.read_text(encoding="utf-8"),
        hmac_path.read_text(encoding="utf-8").strip(),
    )


def read_bm25_sidecar(db_path: Path) -> tuple[str, str] | None:
    """Return ``(json_text, hmac_signature)`` from object storage or local path."""
    scope = resolve_bm25_storage_scope(db_path)
    backend_name = bm25_storage_backend_name()
    if scope is not None and backend_name != "local":
        org_id, project_id = scope
        storage = resolve_bm25_object_storage()
        json_bytes = storage.read(org_id, project_id, BM25_JSON_NAME)
        hmac_bytes = storage.read(org_id, project_id, BM25_HMAC_NAME)
        if json_bytes is None or hmac_bytes is None:
            return _read_local_sidecar(db_path)
        return json_bytes.decode("utf-8"), hmac_bytes.decode("utf-8").strip()
    return _read_local_sidecar(db_path)


def write_bm25_sidecar(db_path: Path, *, json_text: str, hmac_text: str) -> None:
    """Persist BM25 JSON + HMAC via configured backend (and local cache when writable)."""
    from local_rag.security.paths import replace_file_under_root, write_text_under_root

    scope = resolve_bm25_storage_scope(db_path)
    backend_name = bm25_storage_backend_name()
    if scope is not None and backend_name != "local":
        org_id, project_id = scope
        storage = resolve_bm25_object_storage()
        storage.write(org_id, project_id, BM25_JSON_NAME, json_text.encode("utf-8"))
        storage.write(org_id, project_id, BM25_HMAC_NAME, hmac_text.encode("utf-8"))
    try:
        db_path.mkdir(parents=True, exist_ok=True)
        write_text_under_root(db_path, "bm25_corpus.json.tmp", json_text)
        write_text_under_root(db_path, "bm25_index.hmac.tmp", hmac_text)
        replace_file_under_root(db_path, "bm25_corpus.json.tmp", BM25_JSON_NAME)
        replace_file_under_root(db_path, "bm25_index.hmac.tmp", BM25_HMAC_NAME)
    except OSError as exc:
        log.warning("[bm25] Sidecar write failed path=%s: %s", db_path, exc)
        if backend_name != "local":
            return
        raise


def write_bm25_sidecar_atomic(db_path: Path, *, json_text: str) -> None:
    """Persist BM25 as a single atomic write with the HMAC embedded in the JSON.

    Unlike :func:`write_bm25_sidecar`, this performs only one ``os.replace`` on
    the local filesystem, eliminating the crash window that existed between the
    two separate replace calls.  Any stale HMAC sidecar from the old format is
    removed after the new file lands so the load path won't fall back to a stale
    signature.
    """
    from local_rag.security.paths import replace_file_under_root, write_text_under_root

    scope = resolve_bm25_storage_scope(db_path)
    backend_name = bm25_storage_backend_name()
    if scope is not None and backend_name != "local":
        org_id, project_id = scope
        storage = resolve_bm25_object_storage()
        storage.write(org_id, project_id, BM25_JSON_NAME, json_text.encode("utf-8"))
        # HMAC is embedded in the JSON; delete any stale sidecar object.
        try:
            storage.delete(org_id, project_id, BM25_HMAC_NAME)
        except Exception:
            pass
    try:
        db_path.mkdir(parents=True, exist_ok=True)
        write_text_under_root(db_path, "bm25_corpus.json.tmp", json_text)
        replace_file_under_root(db_path, "bm25_corpus.json.tmp", BM25_JSON_NAME)
        # Remove stale two-file sidecar; non-fatal if absent.
        (db_path / BM25_HMAC_NAME).unlink(missing_ok=True)
    except OSError as exc:
        log.warning("[bm25] Sidecar write failed path=%s: %s", db_path, exc)
        if backend_name != "local":
            return
        raise


def delete_bm25_sidecar(db_path: Path) -> None:
    scope = resolve_bm25_storage_scope(db_path)
    backend_name = bm25_storage_backend_name()
    if scope is not None and backend_name != "local":
        org_id, project_id = scope
        storage = resolve_bm25_object_storage()
        storage.delete(org_id, project_id, BM25_JSON_NAME)
        storage.delete(org_id, project_id, BM25_HMAC_NAME)
    (db_path / BM25_JSON_NAME).unlink(missing_ok=True)
    (db_path / BM25_HMAC_NAME).unlink(missing_ok=True)
