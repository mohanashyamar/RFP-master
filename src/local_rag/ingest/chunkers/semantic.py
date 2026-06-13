"""Sentence-boundary chunking implementation."""

from __future__ import annotations

import re

from local_rag.contracts.parser import Chunk
from local_rag.ingest.chunkers.semantic_split import (
    append_sentence,
    buffer_with_overlap,
    flush_chunk,
)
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
            candidate = append_sentence(buffer, sentence)
            if buffer and len(candidate) > max_chars:
                flush_chunk(chunks, buffer, metadata)
                buffer = buffer_with_overlap(chunks[-1].text, sentence, overlap)
                continue
            buffer = candidate
        flush_chunk(chunks, buffer, metadata)
        return chunks
