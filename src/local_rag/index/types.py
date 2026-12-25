"""Index layer types and BM25 tokenization helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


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
    project_id: str = ""
    corpus_type: str = ""
    access_mode: str = "open"
    access_read: str = ""
    pii_detected: str = ""
    bboxes: list[dict[str, Any]] = field(default_factory=list)
    section_heading: str = ""


@dataclass
class SearchDiagnostics:
    """Operational metadata for a search call."""
    variant_count: int
    variant_failures: int
    candidate_count: int
    skipped_large_corpus: bool = False


@dataclass
class KBStatus:
    """Knowledge base health snapshot."""
    ready: bool
    chunk_count: int
    source_files: list[str]
    embedding_model: str
    db_path: str
    message: str = ""
    collection_name: str = ""


def similarity_from_chroma_cosine_distance(distance: float) -> float:
    raw_similarity = 1.0 - float(distance)
    return max(0.0, min(1.0, raw_similarity))


_MAX_BM25_TOKENIZE_CHARS = 200_000
_BM25_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize_for_bm25(text: str) -> list[str]:
    """Tokenize for BM25 without regex backtracking on untrusted long input."""
    snippet = text[:_MAX_BM25_TOKENIZE_CHARS].lower()
    return _BM25_TOKEN.findall(snippet)
