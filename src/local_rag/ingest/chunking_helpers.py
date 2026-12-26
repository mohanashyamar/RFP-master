"""Chunk payload builders used during file parsing."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
import threading
from typing import Any, Protocol

from local_rag.ingest.chunking_helpers_meta import tabular_meta_fields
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


_SPLITTER_CACHE_MAX = 128
_splitter_cache: OrderedDict[tuple, _TextSplitter] = OrderedDict()
_splitter_cache_lock = threading.Lock()



def _effective_chars_per_token(sample_text: str | None = None) -> int:
    """Use a conservative char/token budget for non-Latin scripts and dense JSON/code."""
    if not sample_text:
        return 4
    sample = sample_text[:4000]
    total = len(sample)
    if total == 0:
        return 4
    non_ascii = sum(1 for ch in sample if ord(ch) > 127)
    if (non_ascii / total) > 0.20:
        return 2
    punct_density = sum(1 for ch in sample if ch in '{}[]":,;()=<>') / total
    if punct_density > 0.15:
        return 3
    return 4


def _make_character_splitter(
    chunk_size_tokens: int,
    chunk_overlap_tokens: int,
    *,
    chars_per_token: int = 4,
) -> _TextSplitter:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    cpt = max(2, min(4, int(chars_per_token)))
    chunk_size = max(128, chunk_size_tokens * cpt)
    overlap = max(0, chunk_overlap_tokens * cpt)
    if overlap >= chunk_size:
        overlap = max(0, chunk_size - 1)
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


def make_token_splitter(*, sample_text: str | None = None) -> _TextSplitter:
    from local_rag.org.context import get_active_org_id
    from local_rag.project.context import get_active_project_id

    cfg = active_rag_config()
    cpt = _effective_chars_per_token(sample_text)
    cache_key = (
        get_active_org_id() or "",
        get_active_project_id() or "",
        cfg.models.embedding_model,
        cfg.ingest.chunk_size_tokens,
        cfg.ingest.chunk_overlap_tokens,
        cpt,
    )
    with _splitter_cache_lock:
        cached = _splitter_cache.get(cache_key)
        if cached is not None:
            _splitter_cache.move_to_end(cache_key)
            return cached
    splitter = _make_character_splitter(
        cfg.ingest.chunk_size_tokens,
        cfg.ingest.chunk_overlap_tokens,
        chars_per_token=cpt,
    )
    with _splitter_cache_lock:
        _splitter_cache[cache_key] = splitter
        _splitter_cache.move_to_end(cache_key)
        while len(_splitter_cache) > _SPLITTER_CACHE_MAX:
            _splitter_cache.popitem(last=False)
    return splitter


def _redact_all_suspicious(text: str, hits: tuple[str, ...]) -> str:
    from local_rag.ingest.content_safety import redact_suspicious_spans
    if "instruction_pattern" in hits:
        text = redact_suspicious_spans(text)
    return text


def _pii_redact_enabled() -> bool:
    import os

    return os.getenv("PII_INGEST_REDACT", "").strip().lower() in {"1", "true", "yes"}


def _apply_pii_redaction(text: str) -> str:
    if not _pii_redact_enabled():
        return text
    from local_rag.security.pii_scan import redact_pii_spans

    return redact_pii_spans(text)


def _safety_process_chunk_text(
    raw_text: str,
    *,
    source_label: str,
    chunk_kind: str | None = None,
    quarantine_suspicious: bool = False,
) -> str | None:
    """Sanitize chunk text. Returns None only when content is suspicious AND quarantine_suspicious is enabled; otherwise returns sanitized (possibly redacted) text."""
    cleaned_text, safety = sanitize_chunk_text(raw_text)
    cleaned_text = _apply_pii_redaction(cleaned_text)
    if safety.is_suspicious and quarantine_suspicious:
        if chunk_kind in _TABULAR_CHUNK_KINDS:
            log_content_safety_event(source=source_label, report=safety, action="tabular_warn")
            cleaned_text = _redact_all_suspicious(cleaned_text, safety.suspicious_hits)
            return cleaned_text.strip() or None
        log_content_safety_event(source=source_label, report=safety, action="quarantine")
        return None
    if safety.is_suspicious:
        log_content_safety_event(source=source_label, report=safety, action="sanitize")
        cleaned_text = _redact_all_suspicious(cleaned_text, safety.suspicious_hits)
    return cleaned_text


def _pii_fields_for_text(text: str) -> dict[str, str]:
    from local_rag.security.pii_scan import scan_text_for_pii

    report = scan_text_for_pii(text)
    if not report.detected:
        return {}
    return {"pii_detected": ",".join(report.categories)}


_TABULAR_CHUNK_KINDS = frozenset({
    "summary", "row", "column_slice", "group_summary", "zone_prose", "section_label",
})


def append_tabular_chunk(
    output: list[dict],
    *,
    raw_text: str,
    section_meta: dict,
    ingest_source: str,
    source_label: str = "",
    dropped: list[int] | None = None,
    quarantine_suspicious: bool = False,
    tabular_min_chars: int = 0,
    content_hash_excludes_source_prefix: bool = False,
) -> None:
    candidate = _safety_process_chunk_text(
        raw_text,
        source_label=source_label or "tabular",
        chunk_kind=str(section_meta.get("chunk_kind") or ""),
        quarantine_suspicious=quarantine_suspicious,
    )
    if candidate is None:
        return
    candidate = candidate.strip()
    if len(candidate) < tabular_min_chars:
        if dropped is not None:
            dropped[0] += 1
        return
    raw_rerank = (section_meta.get("rerank_text") or "").strip()
    if raw_rerank:
        safe_rerank = _safety_process_chunk_text(
            raw_rerank,
            source_label=source_label or "tabular",
            chunk_kind=str(section_meta.get("chunk_kind") or ""),
            quarantine_suspicious=quarantine_suspicious,
        )
        rerank_text = (safe_rerank or "").strip() or candidate
    else:
        rerank_text = candidate
    rerank_text_truncated = rerank_text[:1800]
    pii = {**_pii_fields_for_text(candidate), **_pii_fields_for_text(rerank_text_truncated)}
    output.append({
        "embed_text": candidate,
        "rerank_text": rerank_text_truncated,
        "heading": "",
        "page": section_meta.get("page", 1),
        "total": section_meta.get("total", 1),
        "content_hash": content_hash_for_chunk(
            embed_text=candidate,
            chunk_text=candidate,
            excludes_source_prefix=content_hash_excludes_source_prefix,
        ),
        "ingest_source": ingest_source,
        **tabular_meta_fields(section_meta),
        **pii,
    })


def _split_prose_section(
    *,
    use_parent_child: bool,
    parent_doc,
    header_docs: list,
    filepath: Path,
    token_splitter: _TextSplitter | None,
) -> tuple[list, str | None, str | None]:
    from local_rag.ingest.chunkers import resolve_prose_splitter_for_text

    if not use_parent_child:
        section_text = "\n".join(doc.page_content for doc in header_docs)
        splitter = token_splitter or resolve_prose_splitter_for_text(section_text)
        return splitter.split_documents(header_docs), None, None
    parent_text = parent_doc.page_content.strip()
    if not parent_text:
        return [], None, None
    section_id = make_section_id(filepath.name, parent_text)
    safe_parent = cap_parent_text(parent_text)
    splitter = token_splitter or resolve_prose_splitter_for_text(parent_text)
    return splitter.split_documents([parent_doc]), section_id, safe_parent


def _prose_chunk_payload(
    *,
    chunk_doc,
    filepath: Path,
    section_meta: dict,
    ingest_source: str,
    use_parent_child: bool,
    section_id: str | None,
    safe_parent: str | None,
    dropped: list[int] | None = None,
    quarantine_suspicious: bool = False,
    min_chunk_chars: int = 0,
    content_hash_excludes_source_prefix: bool = False,
) -> dict | None:
    raw_chunk = chunk_doc.page_content.strip()
    cleaned = _safety_process_chunk_text(
        raw_chunk,
        source_label=filepath.name,
        quarantine_suspicious=quarantine_suspicious,
    )
    if cleaned is None:
        return None
    if not cleaned or len(cleaned) < min_chunk_chars:
        if dropped is not None:
            dropped[0] += 1
        return None
    heading = build_heading(chunk_doc.metadata) or str(section_meta.get("section_heading") or "").strip()
    embed_text = build_embed_text(cleaned, filepath.name, heading)
    payload: dict = {
        "embed_text": embed_text,
        "rerank_text": cleaned[:1800],
        "heading": heading,
        "page": section_meta.get("page", 1),
        "total": section_meta.get("total", 1),
        "content_hash": content_hash_for_chunk(
            embed_text=embed_text,
            chunk_text=cleaned,
            excludes_source_prefix=content_hash_excludes_source_prefix,
        ),
        "ingest_source": ingest_source,
    }
    section_heading = str(section_meta.get("section_heading") or heading or "").strip()
    if section_heading:
        payload["section_heading"] = section_heading
    raw_bboxes = section_meta.get("bboxes")
    if isinstance(raw_bboxes, list) and raw_bboxes:
        payload["bboxes"] = list(raw_bboxes)
    block_type = str(section_meta.get("block_type") or "").strip()
    if block_type:
        payload["block_type"] = block_type
    if use_parent_child:
        payload["section_id"] = section_id
        payload["parent_text"] = safe_parent
    payload.update(_pii_fields_for_text(cleaned))
    return payload


def append_prose_chunks(
    output: list[dict],
    *,
    filepath: Path,
    section_meta: dict,
    header_docs: list,
    token_splitter: _TextSplitter | None,
    ingest_source: str,
    dropped: list[int] | None = None,
    quarantine_suspicious: bool = False,
    min_chunk_chars: int = 0,
    content_hash_excludes_source_prefix: bool = False,
    parent_child_rollup: bool = False,
) -> None:
    parent_iter = header_docs if parent_child_rollup else [None]
    for parent_doc in parent_iter:
        token_chunks, section_id, safe_parent = _split_prose_section(
            use_parent_child=parent_child_rollup,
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
                use_parent_child=parent_child_rollup,
                section_id=section_id,
                safe_parent=safe_parent,
                dropped=dropped,
                quarantine_suspicious=quarantine_suspicious,
                min_chunk_chars=min_chunk_chars,
                content_hash_excludes_source_prefix=content_hash_excludes_source_prefix,
            )
            if payload is not None:
                output.append(payload)
