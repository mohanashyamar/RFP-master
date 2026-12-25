"""Pluggable object storage for BM25 sidecar files (local filesystem or S3/MinIO)."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path

from local_rag.index.vector_validation import validate_path_segment
from local_rag.logger import log
from local_rag.org.storage import project_bm25_path

BM25_JSON_NAME = "bm25_corpus.json"
BM25_JSON_TMP_NAME = "bm25_corpus.json.tmp"
BM25_HMAC_NAME = "bm25_index.hmac"
BM25_STORAGE_DEFAULT_PREFIX = "bm25/"


def bm25_storage_backend_name(org_id: str | None = None) -> str:
    from local_rag.db.org_bm25_config_resolve import resolve_bm25_storage_config
    from local_rag.org.context import get_active_org_id

    oid = (org_id or "").strip() or (get_active_org_id() or "").strip() or None
    return resolve_bm25_storage_config(oid).storage_backend


def parse_org_project_from_bm25_path(db_path: Path) -> tuple[str, str] | None:
    """Parse org_id and project_id from .../orgs/{org}/bm25/{project}."""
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
        safe_org = validate_path_segment(org_id, label="org_id")
        safe_project = validate_path_segment(project_id, label="project_id")
        safe_name = validate_path_segment(object_name, label="object_name")
        base = project_bm25_path(safe_org, safe_project).resolve()
        candidate = (base / safe_name).resolve()
        try:
            candidate.relative_to(base)
        except ValueError as exc:
            raise ValueError(f"BM25 object path escapes tenant root: {object_name!r}") from exc
        return candidate

    def read(self, org_id: str, project_id: str, object_name: str) -> bytes | None:
        path = self._object_path(org_id, project_id, object_name)
        if not path.is_file():
            return None
        return path.read_bytes()

    def write(self, org_id: str, project_id: str, object_name: str, data: bytes) -> None:
        path = self._object_path(org_id, project_id, object_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    def delete(self, org_id: str, project_id: str, object_name: str) -> None:
        self._object_path(org_id, project_id, object_name).unlink(missing_ok=True)


class S3BM25StorageBackend(BM25StorageBackend):
    def __init__(
        self,
        *,
        bucket: str,
        prefix: str,
        endpoint_url: str | None = None,
        credentials: dict[str, str] | None = None,
    ) -> None:
        if not bucket:
            raise RuntimeError("BM25 bucket name is required when BM25_STORAGE_BACKEND=s3")
        self._bucket = bucket
        self._prefix = prefix if prefix.endswith("/") else f"{prefix}/"
        self._endpoint_url = (endpoint_url or "").strip() or None
        self._credentials = dict(credentials or {})

    def _client(self):
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError(
                "boto3 is required for BM25 S3 storage (pip install local-rag[s3])",
            ) from exc
        kwargs: dict[str, str] = {}
        access_key = (self._credentials.get("access_key_id") or "").strip()
        secret_key = (self._credentials.get("secret_access_key") or "").strip()
        session_token = (self._credentials.get("session_token") or "").strip()
        if access_key and secret_key:
            kwargs["aws_access_key_id"] = access_key
            kwargs["aws_secret_access_key"] = secret_key
        if session_token:
            kwargs["aws_session_token"] = session_token
        if self._endpoint_url:
            kwargs["endpoint_url"] = self._endpoint_url
        return boto3.client("s3", **kwargs)

    def _object_key(self, org_id: str, project_id: str, object_name: str) -> str:
        safe_org = validate_path_segment(org_id, label="org_id")
        safe_project = validate_path_segment(project_id, label="project_id")
        safe_name = validate_path_segment(object_name, label="object_name")
        return f"{self._prefix}{safe_org}/{safe_project}/{safe_name}"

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


def resolve_bm25_object_storage(org_id: str | None = None) -> BM25StorageBackend:
    from local_rag.db.org_bm25_config_resolve import resolve_bm25_storage_config
    from local_rag.org.context import get_active_org_id

    oid = (org_id or "").strip() or (get_active_org_id() or "").strip() or None
    cfg = resolve_bm25_storage_config(oid)
    if cfg.storage_backend == "local":
        return LocalFilesystemBM25Backend()
    if cfg.storage_backend == "s3":
        if not cfg.bucket_name:
            raise RuntimeError("BM25 bucket is required when storage_backend=s3")
        creds = {}
        if cfg.access_key_id and cfg.secret_access_key:
            creds = {
                "access_key_id": cfg.access_key_id,
                "secret_access_key": cfg.secret_access_key,
            }
            if cfg.session_token:
                creds["session_token"] = cfg.session_token
        return S3BM25StorageBackend(
            bucket=cfg.bucket_name,
            prefix=cfg.prefix,
            endpoint_url=cfg.endpoint_url,
            credentials=creds,
        )
    if cfg.storage_backend == "gcs":
        raise ValueError("BM25 GCS storage is not implemented; use BM25_STORAGE_BACKEND=s3 or local")
    raise ValueError(f"Unsupported BM25 storage backend: {cfg.storage_backend!r}")


def _read_local_sidecar(db_path: Path) -> tuple[str, str] | None:
    json_path = db_path / BM25_JSON_NAME
    hmac_path = db_path / BM25_HMAC_NAME
    if not json_path.is_file() or not hmac_path.is_file():
        return None
    return (
        json_path.read_text(encoding="utf-8"),
        hmac_path.read_text(encoding="utf-8").strip(),
    )


def read_bm25_inline_json(db_path: Path) -> str | None:
    """Return raw BM25 JSON text from remote object storage when configured."""
    scope = resolve_bm25_storage_scope(db_path)
    scope_org = scope[0] if scope is not None else None
    backend_name = bm25_storage_backend_name(org_id=scope_org)
    if scope is not None and backend_name != "local":
        org_id, project_id = scope
        storage = resolve_bm25_object_storage(org_id=org_id)
        json_bytes = storage.read(org_id, project_id, BM25_JSON_NAME)
        if json_bytes is not None:
            return json_bytes.decode("utf-8")
    return None


def read_bm25_sidecar(db_path: Path) -> tuple[str, str] | None:
    """Return (json_text, hmac_signature) from object storage or local path."""
    scope = resolve_bm25_storage_scope(db_path)
    scope_org = scope[0] if scope is not None else None
    backend_name = bm25_storage_backend_name(org_id=scope_org)
    if scope is not None and backend_name != "local":
        org_id, project_id = scope
        storage = resolve_bm25_object_storage(org_id=org_id)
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
    scope_org = scope[0] if scope is not None else None
    backend_name = bm25_storage_backend_name(org_id=scope_org)
    if scope is not None and backend_name != "local":
        org_id, project_id = scope
        storage = resolve_bm25_object_storage(org_id=org_id)
        storage.write(org_id, project_id, BM25_JSON_NAME, json_text.encode("utf-8"))
        storage.write(org_id, project_id, BM25_HMAC_NAME, hmac_text.encode("utf-8"))
    try:
        db_path.mkdir(parents=True, exist_ok=True)
        write_text_under_root(db_path, BM25_JSON_TMP_NAME, json_text)
        write_text_under_root(db_path, "bm25_index.hmac.tmp", hmac_text)
        replace_file_under_root(db_path, BM25_JSON_TMP_NAME, BM25_JSON_NAME)
        replace_file_under_root(db_path, "bm25_index.hmac.tmp", BM25_HMAC_NAME)
    except OSError as exc:
        log.warning("[bm25] Sidecar write failed path=%s: %s", db_path, exc)
        if backend_name != "local":
            return
        raise


def write_bm25_sidecar_atomic(db_path: Path, *, json_text: str) -> None:
    """Persist BM25 as a single atomic write with the HMAC embedded in the JSON."""
    from local_rag.security.paths import replace_file_under_root, write_text_under_root

    scope = resolve_bm25_storage_scope(db_path)
    scope_org = scope[0] if scope is not None else None
    backend_name = bm25_storage_backend_name(org_id=scope_org)
    if scope is not None and backend_name != "local":
        org_id, project_id = scope
        storage = resolve_bm25_object_storage(org_id=org_id)
        storage.write(org_id, project_id, BM25_JSON_NAME, json_text.encode("utf-8"))
        try:
            storage.delete(org_id, project_id, BM25_HMAC_NAME)
        except Exception:
            pass
    try:
        db_path.mkdir(parents=True, exist_ok=True)
        write_text_under_root(db_path, BM25_JSON_TMP_NAME, json_text)
        replace_file_under_root(db_path, BM25_JSON_TMP_NAME, BM25_JSON_NAME)
        (db_path / BM25_HMAC_NAME).unlink(missing_ok=True)
    except OSError as exc:
        log.warning("[bm25] Sidecar write failed path=%s: %s", db_path, exc)
        if backend_name != "local":
            return
        raise


def delete_bm25_sidecar(db_path: Path) -> None:
    scope = resolve_bm25_storage_scope(db_path)
    scope_org = scope[0] if scope is not None else None
    backend_name = bm25_storage_backend_name(org_id=scope_org)
    if scope is not None and backend_name != "local":
        org_id, project_id = scope
        storage = resolve_bm25_object_storage(org_id=org_id)
        storage.delete(org_id, project_id, BM25_JSON_NAME)
        storage.delete(org_id, project_id, BM25_HMAC_NAME)
    (db_path / BM25_JSON_NAME).unlink(missing_ok=True)
    (db_path / BM25_HMAC_NAME).unlink(missing_ok=True)
