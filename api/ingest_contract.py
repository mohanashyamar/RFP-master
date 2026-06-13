"""Shared ingest API types and upload helpers (project-scoped routes)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from pydantic import BaseModel, field_validator

from api.upload_limits import MAX_UPLOAD_BYTES


class StartRequest(BaseModel):
    formats: Optional[list[str]] = None
    clean_first: bool = False
    sweep_removed_sources: bool = True
    run_after_utc: Optional[str] = None
    webhook_url: Optional[str] = None
    priority: Optional[str] = "standard"

    @field_validator("webhook_url")
    @classmethod
    def _validate_webhook_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        url = value.strip()
        if not url:
            return None
        if not url.startswith("https://"):
            raise ValueError("webhook_url must use https://")
        return url

    @field_validator("priority")
    @classmethod
    def _validate_priority(cls, value: str | None) -> str | None:
        if value is None:
            return "standard"
        normalized = value.strip().lower()
        if normalized not in {"standard", "high"}:
            raise ValueError("priority must be 'standard' or 'high'")
        return normalized


class DryRunRequest(BaseModel):
    """Parse/diff only — scheduling and webhook fields are not supported."""

    formats: Optional[list[str]] = None
    clean_first: bool = False
    sweep_removed_sources: bool = True


@dataclass
class IngestFileOutcome:
    source: str
    status: str
    chunks_added: int = 0
    chunks_deleted: int = 0
    error_code: str | None = None
    error_message: str | None = None
    elapsed_ms: float = 0.0


def max_upload_label() -> str:
    if MAX_UPLOAD_BYTES >= 1024 * 1024:
        return f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB"
    return f"{MAX_UPLOAD_BYTES // 1024} KB"


def upload_too_large_detail(size_bytes: int) -> str | None:
    if size_bytes > MAX_UPLOAD_BYTES:
        return f"File too large. Maximum allowed: {max_upload_label()}."
    return None
