"""Types for per-organization BM25 object storage."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

BM25_BACKEND_LOCAL = "local"
BM25_BACKEND_S3 = "s3"
SUPPORTED_BM25_BACKENDS = frozenset({BM25_BACKEND_LOCAL, BM25_BACKEND_S3})


@dataclass(frozen=True)
class OrgBm25ConfigRow:
    org_id: str
    storage_backend: str | None
    bucket_name: str | None
    prefix: str | None
    endpoint_url: str | None
    credentials_enc: str | None
    updated_at: datetime | None


@dataclass(frozen=True)
class ResolvedBm25StorageConfig:
    org_id: str | None
    storage_backend: str
    bucket_name: str | None
    prefix: str
    endpoint_url: str | None
    access_key_id: str | None
    secret_access_key: str | None
    session_token: str | None
