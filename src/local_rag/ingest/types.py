"""Ingest pipeline result types."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class IngestResult:
    added: int
    deleted: int
    unchanged: int
    quarantined: int = 0
    errors: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0
