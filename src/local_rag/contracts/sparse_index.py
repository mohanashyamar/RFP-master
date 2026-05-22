"""Sparse (BM25) index protocol."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class SparseIndex(Protocol):
    """Keyword sparse retrieval index."""

    def build(self, corpus: list[str], ids: list[str]) -> None:
        ...

    def query(self, text: str, top_n: int) -> list[tuple[str, float]]:
        ...

    def save(self, path: Path) -> None:
        ...

    def load(self, path: Path) -> bool:
        ...

    def count(self) -> int:
        ...
