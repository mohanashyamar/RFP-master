"""Shared ingest API types and upload helpers (project-scoped routes)."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from api.upload_limits import MAX_UPLOAD_BYTES


class StartRequest(BaseModel):
    formats: Optional[list[str]] = None
    clean_first: bool = False
    sweep_removed_sources: bool = False


def max_upload_label() -> str:
    if MAX_UPLOAD_BYTES >= 1024 * 1024:
        return f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB"
    return f"{MAX_UPLOAD_BYTES // 1024} KB"


def upload_too_large_detail(size_bytes: int) -> str | None:
    if size_bytes > MAX_UPLOAD_BYTES:
        return f"File too large. Maximum allowed: {max_upload_label()}."
    return None
