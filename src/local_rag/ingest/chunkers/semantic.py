"""Sentence-boundary chunking implementation."""

from __future__ import annotations

import re

from local_rag.contracts.parser import Chunk
from local_rag.runtime_config.access import active_rag_config

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_CHARS_PER_TOKEN = 4


class SemanticTextChunker:
    """Merge sentences up to the configured token budget."""

    def split(self, text: str, metadata: dict) -> list[Chunk]:
        cfg = active_rag_config().ingest
        max_chars = max(256, cfg.chunk_size_tokens * _CHARS_PER_TOKEN)
        overlap = max(0, cfg.chunk_overlap_tokens * _CHARS_PER_TOKEN)
        sentences = [part.strip() for part in _SENTENCE_SPLIT.split(text) if part.strip()]
        if not sentences:
            cleaned = text.strip()
            if not cleaned:
                return []
            return [Chunk(text=cleaned, metadata=dict(metadata))]
        chunks: list[Chunk] = []
        buffer = ""
        for sentence in sentences:
            candidate = f"{buffer} {sentence}".strip() if buffer else sentence
            if buffer and len(candidate) > max_chars:
                chunks.append(Chunk(text=buffer.strip(), metadata=dict(metadata)))
                buffer = sentence
                if overlap > 0 and chunks:
                    tail = chunks[-1].text[-overlap:].strip()
                    if tail:
                        buffer = f"{tail} {sentence}".strip()
                    else:
                        buffer = sentence
                continue
            buffer = candidate
        if buffer.strip():
            chunks.append(Chunk(text=buffer.strip(), metadata=dict(metadata)))
        return chunks
