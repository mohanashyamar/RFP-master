"""Chunk payload builders used during file parsing."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Protocol

from local_rag.ingest.content_safety import (
    content_hash_for_chunk,
    log_content_safety_event,
    sanitize_chunk_text,
)
from local_rag.runtime_config.access import active_rag_config
from local_rag.index.parent_child import cap_parent_text, make_section_id
from local_rag.logger import log


class _TextSplitter(Protocol):
    def split_text(self, text: str) -> list[str]: ...


_splitter_cache: dict[tuple[str, int, int], _TextSplitter] = {}


def _uses_remote_embedding() -> bool:
    if os.getenv("EMBEDDING_SERVER_URL", "").strip():
        return True
    if os.getenv("CHROMA_HOST", "").strip():
        return True
    return False


def _make_character_splitter(chunk_size_tokens: int, chunk_overlap_tokens: int) -> _TextSplitter:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    chars_per_token = 4
    chunk_size = max(256, chunk_size_tokens * chars_per_token)
    overlap = max(0, chunk_overlap_tokens * chars_per_token)
    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=overlap,
        length_function=len,
    )


def build_heading(chunk_meta: dict) -> str:
    parts = [chunk_meta.get("H1", ""), chunk_meta.get("H2", ""), chunk_meta.get("H3", "")]
    return " > ".join(part for part in parts if part).strip()


def build_embed_text(chunk_text: str, source: str, heading: str) -> str:
    if heading:
        return f"[Source: {source} | Section: {heading}]\n{chunk_text}"
    return f"[Source: {source}]\n{chunk_text}"


def make_token_splitter() -> _TextSplitter:
    cfg = active_rag_config()
    cache_key = (
        cfg.models.embedding_model,
        cfg.ingest.chunk_size_tokens,
        cfg.ingest.chunk_overlap_tokens,
    )
    cached = _splitter_cache.get(cache_key)
    if cached is not None:
        return cached
    if _uses_remote_embedding():
        splitter = _make_character_splitter(
            cfg.ingest.chunk_size_tokens,
            cfg.ingest.chunk_overlap_tokens,
        )
        _splitter_cache[cache_key] = splitter
        return splitter
    try:
        from langchain_text_splitters import SentenceTransformersTokenTextSplitter

        from local_rag.inference.hf_offline import hf_model_kwargs
    except ImportError:
        log.warning("sentence-transformers unavailable; using character-based chunking")
        splitter = _make_character_splitter(
            cfg.ingest.chunk_size_tokens,
            cfg.ingest.chunk_overlap_tokens,
        )
        _splitter_cache[cache_key] = splitter
        return splitter
    fallback_tokenizer = "sentence-transformers/all-MiniLM-L6-v2"
    splitter_kw = {"model_kwargs": hf_model_kwargs()}
    try:
        splitter = SentenceTransformersTokenTextSplitter(
            model_name=cfg.models.embedding_model,
            chunk_size=cfg.ingest.chunk_size_tokens,
            chunk_overlap=cfg.ingest.chunk_overlap_tokens,
            **splitter_kw,
        )
    except Exception as exc:
        log.warning(
            "Token splitter failed for model %s (%s); falling back to %s",
            cfg.models.embedding_model,
            exc,
            fallback_tokenizer,
        )
        splitter = SentenceTransformersTokenTextSplitter(
            model_name=fallback_tokenizer,
            chunk_size=cfg.ingest.chunk_size_tokens,
            chunk_overlap=cfg.ingest.chunk_overlap_tokens,
            **splitter_kw,
        )
    _splitter_cache[cache_key] = splitter
    return splitter


def _safety_process_chunk_text(raw_text: str, *, source_label: str) -> str | None:
    """Sanitize chunk text; return None when quarantine applies."""
    cleaned_text, safety = sanitize_chunk_text(raw_text)
    ingest_cfg = active_rag_config().ingest
    if safety.is_suspicious and ingest_cfg.quarantine_suspicious:
        log_content_safety_event(source=source_label, report=safety, action="quarantine")
        return None
    if safety.is_suspicious:
        log_content_safety_event(source=source_label, report=safety, action="sanitize")
        from local_rag.ingest.content_safety import redact_suspicious_spans
        if "instruction_pattern" in safety.suspicious_hits:
            cleaned_text = redact_suspicious_spans(cleaned_text)
    return cleaned_text


def append_tabular_chunk(
    output: list[dict],
    *,
    raw_text: str,
    section_meta: dict,
    ingest_source: str,
    source_label: str = "",
) -> None:
    candidate = _safety_process_chunk_text(raw_text, source_label=source_label or "tabular")
    if candidate is None:
        return
    candidate = candidate.strip()
    if len(candidate) < active_rag_config().ingest.min_chunk_chars:
        return
    rerank_text = (section_meta.get("rerank_text") or "").strip() or candidate
    output.append({
        "embed_text": candidate,
        "rerank_text": rerank_text[:1800],
        "heading": "",
        "page": section_meta.get("page", 1),
        "total": section_meta.get("total", 1),
        "content_hash": content_hash_for_chunk(embed_text=candidate, chunk_text=candidate),
        "ingest_source": ingest_source,
    })


def _split_prose_section(
    *,
    use_parent_child: bool,
    parent_doc,
    header_docs: list,
    filepath: Path,
    token_splitter: _TextSplitter,
) -> tuple[list, str | None, str | None]:
    if not use_parent_child:
        return token_splitter.split_documents(header_docs), None, None
    parent_text = parent_doc.page_content.strip()
    if not parent_text:
        return [], None, None
    section_id = make_section_id(filepath.name, parent_text)
    safe_parent = cap_parent_text(parent_text)
    return token_splitter.split_documents([parent_doc]), section_id, safe_parent


def _prose_chunk_payload(
    *,
    chunk_doc,
    filepath: Path,
    section_meta: dict,
    ingest_source: str,
    use_parent_child: bool,
    section_id: str | None,
    safe_parent: str | None,
) -> dict | None:
    raw_chunk = chunk_doc.page_content.strip()
    cleaned = _safety_process_chunk_text(raw_chunk, source_label=filepath.name)
    if cleaned is None:
        return None
    if not cleaned or len(cleaned) < active_rag_config().ingest.min_chunk_chars:
        return None
    heading = build_heading(chunk_doc.metadata)
    embed_text = build_embed_text(cleaned, filepath.name, heading)
    payload: dict = {
        "embed_text": embed_text,
        "rerank_text": cleaned[:1800],
        "heading": heading,
        "page": section_meta.get("page", 1),
        "total": section_meta.get("total", 1),
        "content_hash": content_hash_for_chunk(embed_text=embed_text, chunk_text=cleaned),
        "ingest_source": ingest_source,
    }
    if use_parent_child:
        payload["section_id"] = section_id
        payload["parent_text"] = safe_parent
    return payload


def append_prose_chunks(
    output: list[dict],
    *,
    filepath: Path,
    section_meta: dict,
    header_docs: list,
    token_splitter: _TextSplitter,
    ingest_source: str,
) -> None:
    use_parent_child = bool(active_rag_config().ingest.parent_child_rollup)
    parent_iter = header_docs if use_parent_child else [None]
    for parent_doc in parent_iter:
        token_chunks, section_id, safe_parent = _split_prose_section(
            use_parent_child=use_parent_child,
            parent_doc=parent_doc,
            header_docs=header_docs,
            filepath=filepath,
            token_splitter=token_splitter,
        )
        for chunk_doc in token_chunks:
            payload = _prose_chunk_payload(
                chunk_doc=chunk_doc,
                filepath=filepath,
                section_meta=section_meta,
                ingest_source=ingest_source,
                use_parent_child=use_parent_child,
                section_id=section_id,
                safe_parent=safe_parent,
            )
            if payload is not None:
                output.append(payload)
