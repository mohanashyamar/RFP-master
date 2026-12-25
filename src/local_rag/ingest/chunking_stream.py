"""Streaming parse/chunk iterators (bounded memory per file)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from langchain_text_splitters import MarkdownHeaderTextSplitter

from local_rag.ingest.chunking import (
    HEADERS_TO_SPLIT_ON,
    _append_prose_or_quarantine,
    _append_tabular_or_quarantine,
    _is_tabular_ingest,
)
from local_rag.ingest.chunking_helpers import _TABULAR_CHUNK_KINDS
from local_rag.ingest.parse_files import parse_file


def streaming_chunks_enabled() -> bool:
    import os

    raw = os.getenv("INGEST_STREAMING_CHUNKS", "true").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def stream_window_size() -> int:
    import os

    raw = os.getenv("INGEST_STREAM_WINDOW", "500").strip()
    try:
        return max(50, int(raw))
    except ValueError:
        return 500


def iter_file_chunks_with_quarantine(
    filepath_str: str,
    *,
    ingest_source: str = "api:ingest",
    tallies: dict[str, int] | None = None,
) -> Iterator[dict]:
    """
    Yield chunk payloads one section at a time without holding the full file in memory.

    Optional ``tallies`` dict receives ``quarantined`` and ``dropped`` counts.
    """
    filepath = Path(filepath_str)
    quarantined = 0
    dropped_counter: list[int] = [0]
    ext = filepath.suffix.lower()
    from local_rag.runtime_config.access import active_rag_config

    cfg = active_rag_config()
    ingest_cfg = cfg.ingest
    is_tabular = _is_tabular_ingest(ext, ingest_cfg.excel_markdown_mode)
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=HEADERS_TO_SPLIT_ON,
        strip_headers=False,
    )
    excludes_prefix = ingest_cfg.content_hash_excludes_source_prefix
    from local_rag.ingest.limits_parse import ParsedFileByteBudget

    byte_budget = ParsedFileByteBudget(source_label=filepath.name)
    for raw_text, section_meta in parse_file(str(filepath)):
        byte_budget.add_section(raw_text)
        section_chunks: list[dict] = []
        if is_tabular or str(section_meta.get("chunk_kind") or "") in _TABULAR_CHUNK_KINDS:
            quarantined += _append_tabular_or_quarantine(
                section_chunks,
                raw_text=raw_text,
                section_meta=section_meta,
                ingest_source=ingest_source,
                source_label=filepath.name,
                dropped=dropped_counter,
                quarantine_suspicious=ingest_cfg.quarantine_suspicious,
                tabular_min_chars=ingest_cfg.tabular_min_chars,
                content_hash_excludes_source_prefix=excludes_prefix,
            )
        else:
            quarantined += _append_prose_or_quarantine(
                section_chunks,
                filepath=filepath,
                raw_text=raw_text,
                section_meta=section_meta,
                header_splitter=header_splitter,
                token_splitter=None,
                ingest_source=ingest_source,
                dropped=dropped_counter,
                quarantine_suspicious=ingest_cfg.quarantine_suspicious,
                min_chunk_chars=ingest_cfg.min_chunk_chars,
                content_hash_excludes_source_prefix=excludes_prefix,
                parent_child_rollup=bool(ingest_cfg.parent_child_rollup),
            )
        yield from section_chunks
    if tallies is not None:
        tallies["quarantined"] = quarantined
        tallies["dropped"] = dropped_counter[0]
