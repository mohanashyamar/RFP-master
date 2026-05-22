"""Text chunking protocol."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from local_rag.contracts.parser import Chunk


@runtime_checkable
class TextChunker(Protocol):
    """Split long text into indexable chunks."""

    def split(self, text: str, metadata: dict) -> list[Chunk]:
        ...
