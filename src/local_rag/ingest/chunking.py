"""Parse and chunk source files for ingestion."""

from __future__ import annotations

import hashlib
from pathlib import Path

from langchain_text_splitters import MarkdownHeaderTextSplitter

from local_rag.ingest.chunking_helpers import (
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
    return hashlib.sha256(filepath.read_bytes()).hexdigest()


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
) -> int:
    before = len(output)
    append_tabular_chunk(
        output,
        raw_text=raw_text,
        section_meta=section_meta,
        ingest_source=ingest_source,
        source_label=source_label,
    )
    if len(output) == before and raw_text.strip():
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
    quarantine_suspicious: bool,
) -> int:
    header_docs = header_splitter.split_text(raw_text)
    if not header_docs:
        return 0
    before = len(output)
    append_prose_chunks(
        output,
        filepath=filepath,
        section_meta=section_meta,
        header_docs=header_docs,
        token_splitter=token_splitter,
        ingest_source=ingest_source,
    )
    if len(output) == before and raw_text.strip():
        from local_rag.ingest.content_safety import sanitize_chunk_text
        _, safety = sanitize_chunk_text(raw_text)
        if safety.is_suspicious and quarantine_suspicious:
            return 1
    return 0


def parse_file_chunks_with_quarantine(filepath_str: str) -> tuple[list[dict], int]:
    """
    Parse and chunk one file in a worker process.
    Returns normalized chunk payloads and quarantined chunk count.
    """
    filepath = Path(filepath_str)
    output: list[dict] = []
    quarantined = 0
    ext = filepath.suffix.lower()
    from local_rag.runtime_config.access import active_rag_config

    ingest_cfg = active_rag_config().ingest
    is_tabular = _is_tabular_ingest(ext, ingest_cfg.excel_markdown_mode)
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=HEADERS_TO_SPLIT_ON,
        strip_headers=False,
    )
    token_splitter = None
    ingest_source = "cli:build_db"
    for raw_text, section_meta in parse_file(str(filepath)):
        if is_tabular:
            quarantined += _append_tabular_or_quarantine(
                output,
                raw_text=raw_text,
                section_meta=section_meta,
                ingest_source=ingest_source,
                source_label=filepath.name,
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
            quarantine_suspicious=ingest_cfg.quarantine_suspicious,
        )
    return output, quarantined


def process_file_chunks(filepath_str: str) -> list[dict]:
    """Parse and chunk one file, returning chunk payloads only."""
    chunks, _quarantined = parse_file_chunks_with_quarantine(filepath_str)
    return chunks
