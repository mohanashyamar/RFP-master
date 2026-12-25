"""Parent-child retrieval: index small children, roll up to section parent at search time."""

from __future__ import annotations

from local_rag.runtime_config.access import active_rag_config
from local_rag.ingest.content_safety import content_hash
from local_rag.index.types import SearchResult
from local_rag.ingest.pdf_layout import parse_bboxes_metadata as _parse_hit_bboxes


def make_section_id(source: str, parent_text: str) -> str:
    """Stable section key scoped to source file (avoids cross-file collisions)."""
    normalized = f"{source.strip()}\n{parent_text.strip()}"
    return content_hash(normalized)


def cap_parent_text(parent_text: str) -> str:
    """Limit parent payload stored in Chroma metadata."""
    limit = int(active_rag_config().ingest.parent_text_max_chars)
    text = parent_text.strip()
    if len(text) <= limit:
        return text
    return text[:limit]


def resolve_context_document(stored_doc: str, meta: dict) -> str:
    """LLM context: prefer parent section text when present."""
    parent = (meta.get("parent_text") or "").strip()
    if parent:
        return parent
    return stored_doc


def resolve_section_id(meta: dict) -> str:
    """Section id for fusion dedup (explicit metadata or legacy parent_id)."""
    section = (meta.get("section_id") or meta.get("parent_id") or "").strip()
    return section


def search_result_from_stored_hit(
    doc: str,
    meta: dict,
    *,
    chunk_id: str,
    vector_score: float,
) -> SearchResult:
    """Build SearchResult with optional parent rollup for hybrid retrieval."""
    rerank_passage = (meta.get("rerank_text") or "").strip() or doc
    section_id = resolve_section_id(meta)
    context_doc = resolve_context_document(doc, meta)
    return SearchResult(
        document=context_doc,
        source=meta.get("source", "Unknown"),
        doc_type=meta.get("type", "?").upper(),
        page=meta.get("page", "?"),
        vector_score=vector_score,
        rerank_text=rerank_passage,
        chunk_id=chunk_id,
        section_id=section_id,
        project_id=str(meta.get("project_id") or ""),
        corpus_type=str(meta.get("corpus_type") or ""),
        access_mode=str(meta.get("access_mode") or "open"),
        access_read=str(meta.get("access_read") or ""),
        pii_detected=str(meta.get("pii_detected") or ""),
        bboxes=_parse_hit_bboxes(meta.get("bboxes")),
        section_heading=str(meta.get("section_heading") or meta.get("heading") or ""),
    )
