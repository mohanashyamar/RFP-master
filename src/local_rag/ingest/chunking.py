"""Parse and chunk source files for ingestion."""

from __future__ import annotations

import hashlib
from pathlib import Path

from langchain_text_splitters import MarkdownHeaderTextSplitter

from local_rag.ingest.chunking_helpers import (
    _TABULAR_CHUNK_KINDS,
    append_prose_chunks,
    append_tabular_chunk,
)
from local_rag.ingest.parse_files import parse_file
from local_rag.ingest.tabular.loaders import _EXCEL_EXTENSIONS, _TABULAR_EXTENSIONS
from local_rag.logger import log

HEADERS_TO_SPLIT_ON = [
    ("#", "H1"),
    ("##", "H2"),
    ("###", "H3"),
]


def file_hash(filepath: Path) -> str:
    with filepath.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _is_tabular_ingest(ext: str, excel_markdown_mode: str) -> bool:
    excel_legacy = ext in _EXCEL_EXTENSIONS and excel_markdown_mode in ("pandas_gfm", "markitdown")
    return ext in _TABULAR_EXTENSIONS and not excel_legacy


def _append_tabular_or_quarantine(
    output: list[dict],
    *,
    raw_text: str,
    section_meta: dict,
    ingest_source: str,
    source_label: str,
    dropped: list[int],
    quarantine_suspicious: bool,
    tabular_min_chars: int,
    content_hash_excludes_source_prefix: bool,
) -> int:
    before = len(output)
    dropped_before = dropped[0]
    append_tabular_chunk(
        output,
        raw_text=raw_text,
        section_meta=section_meta,
        ingest_source=ingest_source,
        source_label=source_label,
        dropped=dropped,
        quarantine_suspicious=quarantine_suspicious,
        tabular_min_chars=tabular_min_chars,
        content_hash_excludes_source_prefix=content_hash_excludes_source_prefix,
    )
    if len(output) == before and dropped[0] == dropped_before and raw_text.strip():
        from local_rag.ingest.content_safety import sanitize_chunk_text

        _, safety = sanitize_chunk_text(raw_text)
        if safety.is_suspicious and quarantine_suspicious:
            return 1
    return 0


def _append_prose_or_quarantine(
    output: list[dict],
    *,
    filepath: Path,
    raw_text: str,
    section_meta: dict,
    header_splitter: MarkdownHeaderTextSplitter,
    token_splitter,
    ingest_source: str,
    dropped: list[int],
    quarantine_suspicious: bool,
    min_chunk_chars: int,
    content_hash_excludes_source_prefix: bool,
    parent_child_rollup: bool,
) -> int:
    header_docs = header_splitter.split_text(raw_text)
    if not header_docs:
        if not raw_text.strip():
            return 0
        # Fall back to a flat single-section doc for non-markdown content.
        from langchain_core.documents import Document
        from local_rag.ingest.chunkers import resolve_prose_splitter_for_text
        splitter = token_splitter or resolve_prose_splitter_for_text(raw_text)
        flat_doc = Document(page_content=raw_text, metadata={})
        header_docs = splitter.split_documents([flat_doc])
        if not header_docs:
            log.debug("chunking: no chunks produced from non-markdown section in %s", filepath.name)
            return 0
    before = len(output)
    append_prose_chunks(
        output,
        filepath=filepath,
        section_meta=section_meta,
        header_docs=header_docs,
        token_splitter=token_splitter,
        ingest_source=ingest_source,
        dropped=dropped,
        quarantine_suspicious=quarantine_suspicious,
        min_chunk_chars=min_chunk_chars,
        content_hash_excludes_source_prefix=content_hash_excludes_source_prefix,
        parent_child_rollup=parent_child_rollup,
    )
    # Quarantine count: only count as quarantined when no chunks were produced
    # AND safety flagged the raw text — not for min-char drops (tracked in dropped).
    if len(output) == before and raw_text.strip():
        from local_rag.ingest.content_safety import sanitize_chunk_text
        _, safety = sanitize_chunk_text(raw_text)
        if safety.is_suspicious and quarantine_suspicious:
            return 1
    return 0


def parse_file_chunks_with_quarantine(
    filepath_str: str,
    *,
    ingest_source: str = "api:ingest",
) -> tuple[list[dict], int, int]:
    """
    Parse and chunk one file.
    Returns (chunk_payloads, quarantined_count, dropped_count).
    """
    filepath = Path(filepath_str)
    output: list[dict] = []
    quarantined = 0
    dropped: list[int] = [0]  # mutable counter threaded into helpers
    ext = filepath.suffix.lower()
    from local_rag.runtime_config.access import active_rag_config

    cfg = active_rag_config()
    ingest_cfg = cfg.ingest
    is_tabular = _is_tabular_ingest(ext, ingest_cfg.excel_markdown_mode)
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=HEADERS_TO_SPLIT_ON,
        strip_headers=False,
    )
    token_splitter = None
    excludes_prefix = ingest_cfg.content_hash_excludes_source_prefix
    from local_rag.ingest.limits_parse import ParsedFileByteBudget

    byte_budget = ParsedFileByteBudget(source_label=filepath.name)
    for raw_text, section_meta in parse_file(str(filepath)):
        byte_budget.add_section(raw_text)
        if is_tabular or str(section_meta.get("chunk_kind") or "") in _TABULAR_CHUNK_KINDS:
            quarantined += _append_tabular_or_quarantine(
                output,
                raw_text=raw_text,
                section_meta=section_meta,
                ingest_source=ingest_source,
                source_label=filepath.name,
                dropped=dropped,
                quarantine_suspicious=ingest_cfg.quarantine_suspicious,
                tabular_min_chars=ingest_cfg.tabular_min_chars,
                content_hash_excludes_source_prefix=excludes_prefix,
            )
            continue
        quarantined += _append_prose_or_quarantine(
            output,
            filepath=filepath,
            raw_text=raw_text,
            section_meta=section_meta,
            header_splitter=header_splitter,
            token_splitter=token_splitter,
            ingest_source=ingest_source,
            dropped=dropped,
            quarantine_suspicious=ingest_cfg.quarantine_suspicious,
            min_chunk_chars=ingest_cfg.min_chunk_chars,
            content_hash_excludes_source_prefix=excludes_prefix,
            parent_child_rollup=bool(ingest_cfg.parent_child_rollup),
        )
    return output, quarantined, dropped[0]


def process_file_chunks(filepath_str: str) -> list[dict]:
    """Parse and chunk one file, returning chunk payloads only."""
    chunks, _quarantined, _dropped = parse_file_chunks_with_quarantine(filepath_str)
    return chunks
