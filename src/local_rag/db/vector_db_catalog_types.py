"""Shared types for the vector database catalog."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any


class VectorDbType(StrEnum):
    PGVECTOR = "pgvector"
    CHROMA = "chroma"
    QDRANT = "qdrant"


class VectorDbHosting(StrEnum):
    VENDOR = "vendor"
    BYOD = "byod"


class VectorDbStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    DEACTIVATED = "deactivated"
    FAILED = "failed"


@dataclass(frozen=True)
class VectorDbCatalogRow:
    id: str
    org_id: str | None
    db_type: VectorDbType
    hosting: VectorDbHosting
    status: VectorDbStatus
    display_name: str | None
    endpoint: str | None
    port: int | None
    api_key_enc: str | None
    connection_string_enc: str | None
    collection_name: str | None
    extra_config: dict[str, Any]
    is_default: bool
    error_message: str | None
    created_at: datetime | None
    activated_at: datetime | None
    updated_at: datetime | None


class VectorDbCatalogError(RuntimeError):
    """Base error for vector DB catalog operations."""


class VectorDbNotFoundError(VectorDbCatalogError):
    """Raised when a catalog row is missing."""


class VectorDbConnectionError(VectorDbCatalogError):
    """Raised when catalog connection resolution fails."""
