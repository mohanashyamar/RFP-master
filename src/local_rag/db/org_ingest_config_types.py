"""Types for per-organization ingest configuration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class OrgIngestConfigRow:
    org_id: str
    chunk_quota: int | None = None
    max_file_bytes: int | None = None
    max_section_bytes: int | None = None
    max_concurrent_jobs: int | None = None
    max_files_per_start: int | None = None
    max_staged_bytes: int | None = None
    allowed_extensions: tuple[str, ...] | None = None
    updated_at: datetime | None = None
