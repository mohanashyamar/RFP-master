"""Sentence buffer helpers for semantic text chunking."""

from __future__ import annotations

from local_rag.contracts.parser import Chunk


def append_sentence(buffer: str, sentence: str) -> str:
    return f"{buffer} {sentence}".strip() if buffer else sentence


def buffer_with_overlap(previous_text: str, sentence: str, overlap: int) -> str:
    if overlap <= 0:
        return sentence
    tail = previous_text[-overlap:].strip()
    if not tail:
        return sentence
    return f"{tail} {sentence}".strip()


def flush_chunk(chunks: list[Chunk], buffer: str, metadata: dict) -> str:
    text = buffer.strip()
    if text:
        chunks.append(Chunk(text=text, metadata=dict(metadata)))
    return ""
