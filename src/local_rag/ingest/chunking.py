"""Parse and chunk source files for ingestion."""

from __future__ import annotations

import hashlib
from pathlib import Path

from langchain_text_splitters import MarkdownHeaderTextSplitter

from local_rag.ingest.chunking_helpers import (
    append_prose_chunks,
    append_tabular_chunk,
    make_token_splitter,
)
from local_rag.ingest.content_safety import (
    log_content_safety_event,
    sanitize_chunk_text,
)
from local_rag.ingest.parse_files import parse_file
from local_rag.logger import log

HEADERS_TO_SPLIT_ON = [
    ("#", "H1"),
    ("##", "H2"),
    ("###", "H3"),
]


def file_hash(filepath: Path) -> str:
    return hashlib.sha256(filepath.read_bytes()).hexdigest()[:12]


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
    excel_legacy = ext in {".xlsx", ".xls"} and ingest_cfg.excel_markdown_mode in (
        "pandas_gfm",
        "markitdown",
    )
    is_tabular = ext in {".csv", ".xlsx", ".xls"} and not excel_legacy
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=HEADERS_TO_SPLIT_ON,
        strip_headers=False,
    )
    token_splitter = make_token_splitter()
    ingest_source = "cli:build_db"
    for raw_text, section_meta in parse_file(str(filepath)):
        cleaned_text, safety = sanitize_chunk_text(raw_text)
        if safety.is_suspicious and ingest_cfg.quarantine_suspicious:
            quarantined += 1
            log_content_safety_event(source=filepath.name, report=safety, action="quarantine")
            log.warning(
                f"  Quarantined 1 chunk from {filepath.name} "
                f"({', '.join(safety.suspicious_hits)})"
            )
            continue
        if safety.is_suspicious:
            log_content_safety_event(source=filepath.name, report=safety, action="sanitize")
            log.warning(
                f"  Suspicious content in {filepath.name} ({', '.join(safety.suspicious_hits)}); sanitized"
            )
        raw_text = cleaned_text
        if is_tabular:
            append_tabular_chunk(
                output,
                raw_text=raw_text,
                section_meta=section_meta,
                ingest_source=ingest_source,
            )
            continue
        header_docs = header_splitter.split_text(raw_text)
        if not header_docs:
            continue
        append_prose_chunks(
            output,
            filepath=filepath,
            section_meta=section_meta,
            header_docs=header_docs,
            token_splitter=token_splitter,
            ingest_source=ingest_source,
        )
    return output, quarantined


def process_file_chunks(filepath_str: str) -> list[dict]:
    """Parse and chunk one file, returning chunk payloads only."""
    chunks, _quarantined = parse_file_chunks_with_quarantine(filepath_str)
    return chunks
