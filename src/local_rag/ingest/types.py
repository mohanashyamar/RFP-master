"""Ingest pipeline result types."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class IngestResult:
    added: int
    deleted: int
    unchanged: int
    quarantined: int = 0
    dropped: int = 0
    errors: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0
    bm25_ready: bool = True
    bm25_rebuild_ms: float = 0.0
    cancelled: bool = False
    paused: bool = False
    index_consistent: bool = True
    dry_run: bool = False
    org_id: str | None = None
    project_id: str | None = None
    failed_files: list[str] = field(default_factory=list)
    failed_file_count: int = 0
    total_files: int = 0
    file_outcomes: list[dict] = field(default_factory=list)
    completed_paths: list[str] = field(default_factory=list)
    remaining_paths: list[str] = field(default_factory=list)
