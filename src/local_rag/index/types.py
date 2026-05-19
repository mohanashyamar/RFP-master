"""Index layer types and BM25 tokenization helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass


DEFAULT_TOP_N = 5


@dataclass
class SearchResult:
    """Single ranked result from a vector search."""
    document: str
    source: str
    doc_type: str
    page: str | int
    vector_score: float
    rerank_score: float = 0.0
    raw_rerank_logit: float = 0.0
    rerank_text: str = ""
    chunk_id: str = ""
    section_id: str = ""


@dataclass
class SearchDiagnostics:
    """Operational metadata for a search call."""
    variant_count: int
    variant_failures: int
    candidate_count: int


@dataclass
class KBStatus:
    """Knowledge base health snapshot."""
    ready: bool
    chunk_count: int
    source_files: list[str]
    embedding_model: str
    db_path: str
    message: str = ""


def similarity_from_chroma_cosine_distance(distance: float) -> float:
    raw_similarity = 1.0 - float(distance)
    return max(0.0, min(1.0, raw_similarity))


def tokenize_for_bm25(text: str) -> list[str]:
    lowered = text.lower()
    parts = re.findall(r"[a-z0-9]+", lowered)
    compounds = re.findall(r"[a-z0-9]+(?:[-_/][a-z0-9]+)+", lowered)
    return parts + compounds
