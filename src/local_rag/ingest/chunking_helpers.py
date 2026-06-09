"""Chunk payload builders used during file parsing."""

from __future__ import annotations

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
    splitter = _make_character_splitter(
        cfg.ingest.chunk_size_tokens,
        cfg.ingest.chunk_overlap_tokens,
    )
    _splitter_cache[cache_key] = splitter
    return splitter


def _safety_process_chunk_text(
    raw_text: str,
    *,
    source_label: str,
    chunk_kind: str | None = None,
) -> str | None:
    """Sanitize chunk text. Returns None only when content is suspicious AND quarantine_suspicious is enabled; otherwise returns sanitized (possibly redacted) text."""
    cleaned_text, safety = sanitize_chunk_text(raw_text)
    ingest_cfg = active_rag_config().ingest
    if safety.is_suspicious and ingest_cfg.quarantine_suspicious:
        if chunk_kind in _TABULAR_CHUNK_KINDS:
            log_content_safety_event(source=source_label, report=safety, action="tabular_warn")
            from local_rag.ingest.content_safety import redact_suspicious_spans
            if "instruction_pattern" in safety.suspicious_hits:
                cleaned_text = redact_suspicious_spans(cleaned_text)
            return cleaned_text.strip() or None
        log_content_safety_event(source=source_label, report=safety, action="quarantine")
        return None
    if safety.is_suspicious:
        log_content_safety_event(source=source_label, report=safety, action="sanitize")
        from local_rag.ingest.content_safety import redact_suspicious_spans
        if "instruction_pattern" in safety.suspicious_hits:
            cleaned_text = redact_suspicious_spans(cleaned_text)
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


def _tabular_min_chars() -> int:
    return active_rag_config().ingest.tabular_min_chars


def _tabular_meta_fields(section_meta: dict) -> dict:
    fields: dict = {}
    chunk_kind = section_meta.get("chunk_kind")
    if chunk_kind in _TABULAR_CHUNK_KINDS:
        fields["chunk_kind"] = chunk_kind
    sheet_name = (section_meta.get("sheet_name") or "").strip()
    if sheet_name:
        fields["sheet_name"] = sheet_name
    row_index = section_meta.get("row_index")
    if row_index is not None:
        fields["row_index"] = row_index
    if section_meta.get("truncated"):
        fields["truncated"] = True
    group_label = (section_meta.get("group_label") or "").strip()
    if group_label:
        fields["group_label"] = group_label
    absent_in = (section_meta.get("absent_in") or "").strip()
    if absent_in:
        fields["absent_in"] = absent_in
    if section_meta.get("absent_in_truncated"):
        fields["absent_in_truncated"] = True
    absent_count = section_meta.get("absent_in_count")
    if absent_count is not None:
        fields["absent_in_count"] = absent_count
    period = (section_meta.get("period") or "").strip()
    if period:
        fields["period"] = period
    column_index = section_meta.get("column_index")
    if column_index is not None:
        fields["column_index"] = column_index
    source_row = section_meta.get("source_row")
    if source_row is not None:
        fields["source_row"] = source_row
    source_encoding = (section_meta.get("source_encoding") or "").strip()
    if source_encoding:
        fields["source_encoding"] = source_encoding
    excel_table_name = (section_meta.get("excel_table_name") or "").strip()
    if excel_table_name:
        fields["excel_table_name"] = excel_table_name
    zone = (section_meta.get("zone") or "").strip()
    if zone:
        fields["zone"] = zone
    rows_total = section_meta.get("rows_total")
    if rows_total is not None:
        fields["rows_total"] = rows_total
    rows_included = section_meta.get("rows_included")
    if rows_included is not None:
        fields["rows_included"] = rows_included
    section_id = (section_meta.get("section_id") or "").strip()
    if section_id:
        fields["section_id"] = section_id
    parent_text = (section_meta.get("parent_text") or "").strip()
    if parent_text:
        fields["parent_text"] = parent_text
    columns = (section_meta.get("columns") or "").strip()
    if columns:
        fields["columns"] = columns
    column_types_json = (section_meta.get("column_types_json") or "").strip()
    if column_types_json:
        fields["column_types_json"] = column_types_json
    truncated_fields = (section_meta.get("truncated_fields") or "").strip()
    if truncated_fields:
        fields["truncated_fields"] = truncated_fields
    truncated_chars = section_meta.get("truncated_chars")
    if truncated_chars is not None:
        fields["truncated_chars"] = int(truncated_chars)
    return fields


def append_tabular_chunk(
    output: list[dict],
    *,
    raw_text: str,
    section_meta: dict,
    ingest_source: str,
    source_label: str = "",
) -> None:
    candidate = _safety_process_chunk_text(
        raw_text,
        source_label=source_label or "tabular",
        chunk_kind=str(section_meta.get("chunk_kind") or ""),
    )
    if candidate is None:
        return
    candidate = candidate.strip()
    if len(candidate) < _tabular_min_chars():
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
        **_tabular_meta_fields(section_meta),
        **_pii_fields_for_text(candidate),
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
