"""Document parser protocol."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable


@dataclass
class Chunk:
    """Parsed text segment with metadata."""

    text: str
    metadata: dict


@runtime_checkable
class DocumentParser(Protocol):
    """Parse files of supported extensions into chunks."""

    def parse(self, path: Path) -> list[Chunk]:
        ...

    def supported_extensions(self) -> frozenset[str]:
        ...
