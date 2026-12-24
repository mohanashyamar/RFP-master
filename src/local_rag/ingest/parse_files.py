"""
parse_files.py
--------------
Document parsing for the SmartD ingest pipeline.

Parsing paths:

  TABULAR  (.csv, .tsv, .xlsx, .xls — default for Excel)
    Per sheet: P1 summary chunk + P0 key-value row chunks (self-contained for BGE).
    Optional legacy Excel modes via INGEST_EXCEL_MARKDOWN_MODE=pandas_gfm|markitdown.

  PROSE  (.pdf, .docx, .pptx, .txt, .md, .html, .xml)
    Uses MarkItDown. Yields one chunk per page/slide/section break.

Supported formats: PDF, DOCX, XLSX, XLS, PPTX, TXT, CSV, TSV, HTML, MD, XML
"""

import os
import warnings
from pathlib import Path
from typing import Generator

import pandas as pd
from markitdown import MarkItDown

from local_rag.ingest.tabular import (
    EXT_XLSM,
    EXT_XLSX,
    _EXCEL_EXTENSIONS,
    _TABULAR_EXTENSIONS,
    apply_true_header_row,
    find_true_header_row_index,
    load_excel_sheet_frames,
    normalize_tabular_dataframe,
    read_delimited_file,
    sheet_label_for_delimited,
    yield_sheet_chunks,
)
from local_rag.logger import log

_md_converter = MarkItDown()

SUPPORTED_EXTENSIONS = {
    ".pdf", ".docx", ".doc", EXT_XLSX, EXT_XLSM, ".xlsb", ".ods", ".xls",
    ".pptx", ".ppt", ".txt", ".csv", ".tsv", ".md",
    ".html", ".htm", ".xml",
}

# Re-export for tests and incremental ingest helpers.
_apply_true_header_row = apply_true_header_row
_find_true_header_row_index = find_true_header_row_index
_normalize_tabular_dataframe = normalize_tabular_dataframe
_yield_sheet_chunks = yield_sheet_chunks
_load_excel_sheet_frames = load_excel_sheet_frames


def _normalize_tabular_dataframe_for_md(df: pd.DataFrame) -> pd.DataFrame:
    return normalize_tabular_dataframe(df)


def _legacy_excel_allowed() -> bool:
    return os.getenv("INGEST_ALLOW_LEGACY_EXCEL", "").strip().lower() in {"1", "true", "yes"}


def _warn_legacy_excel_mode(mode: str) -> None:
    log.error(
        "INGEST_EXCEL_MARKDOWN_MODE=%r disables row-level tabular chunking — "
        "retrieval quality will suffer. Switch to tabular (default) and re-ingest.",
        mode,
    )
    warnings.warn(
        f"INGEST_EXCEL_MARKDOWN_MODE={mode!r} is deprecated for retrieval; "
        "use tabular (default) for row-level key-value chunks. "
        "Re-ingest after switching.",
        DeprecationWarning,
        stacklevel=3,
    )


def _parse_excel_pandas_gfm(filepath: str) -> Generator[tuple[str, dict], None, None]:
    if not _legacy_excel_allowed():
        log.error(
            "Legacy Excel mode pandas_gfm blocked — set INGEST_ALLOW_LEGACY_EXCEL=1 to override."
        )
        return
    _warn_legacy_excel_mode("pandas_gfm")
    name = os.path.basename(filepath)
    ext = Path(filepath).suffix.lower()
    loaded = load_excel_sheet_frames(filepath, ext)
    if loaded is None:
        return
    frames, _meta = loaded
    parts: list[str] = []
    for sheet_name, df in frames.items():
        df = _normalize_tabular_dataframe_for_md(df)
        if df.empty:
            log.info("    Sheet '%s': empty after normalize, skipped.", sheet_name)
            continue
        try:
            table_md = df.to_markdown(index=False, tablefmt="github")
        except ImportError as err:
            log.error("  [ERROR] Excel GFM tables require tabulate: %s", err)
            return
        parts.append(f"## {sheet_name}\n{table_md}")
    if not parts:
        log.warning("  [WARN] No sheet content in %s", name)
        return
    full_md = "\n\n".join(parts)
    sections = [s.strip() for s in full_md.split("\n---\n") if s.strip()]
    if not sections:
        sections = [full_md]
    total = len(sections)
    for idx, section in enumerate(sections, start=1):
        if len(section) < 40:
            continue
        yield section, {
            "source": name,
            "type": ext.lstrip("."),
            "page": idx,
            "total": total,
        }


def _parse_excel_legacy(filepath: str) -> Generator[tuple[str, dict], None, None]:
    from local_rag.runtime_config.access import active_rag_config

    mode = active_rag_config().ingest.excel_markdown_mode
    if not _legacy_excel_allowed():
        log.error(
            "Legacy Excel mode %r blocked — set INGEST_ALLOW_LEGACY_EXCEL=1 to override.",
            mode,
        )
        return
    if mode == "markitdown":
        _warn_legacy_excel_mode("markitdown")
        yield from _parse_prose(filepath)
        return
    yield from _parse_excel_pandas_gfm(filepath)


def _parse_tabular(filepath: str) -> Generator[tuple[str, dict], None, None]:
    """Tabular path: CSV, TSV, and Excel (default tabular KV)."""
    from local_rag.runtime_config.access import active_rag_config

    name = os.path.basename(filepath)
    ext = Path(filepath).suffix.lower()
    if ext in _EXCEL_EXTENSIONS:
        mode = active_rag_config().ingest.excel_markdown_mode
        if mode in ("pandas_gfm", "markitdown"):
            yield from _parse_excel_legacy(filepath)
            return
        loaded = load_excel_sheet_frames(filepath, ext, source_name=name)
        if loaded is None:
            return
        sheets, sheet_meta = loaded
        yield from yield_sheet_chunks(name, ext, sheets, sheet_meta=sheet_meta)
        return
    delimited = read_delimited_file(filepath, ext)
    if delimited is None:
        return
    df, encoding = delimited
    label = sheet_label_for_delimited(filepath, ext)
    yield from yield_sheet_chunks(name, ext, {label: df}, source_encoding=encoding)


# ── PDF (optional table extraction) ───────────────────────────────────────────

def _pdf_table_mode() -> str:
    from local_rag.runtime_config.access import active_rag_config
    return str(active_rag_config().ingest.pdf_table_mode or "auto").strip().lower()


def _page_text_excluding_tables(page) -> str:
    """Extract prose after removing table regions already indexed as sheets."""
    tables = []
    try:
        tables = list(page.find_tables() or [])
    except Exception:
        tables = []
    if not tables:
        return (page.extract_text() or "").strip()
    bboxes = [tuple(table.bbox) for table in tables if getattr(table, "bbox", None)]
    if not bboxes:
        return (page.extract_text() or "").strip()

    def _outside_tables(obj: dict) -> bool:
        if obj.get("object_type") != "char":
            return True
        x = (float(obj["x0"]) + float(obj["x1"])) / 2
        y = (float(obj["top"]) + float(obj["bottom"])) / 2
        for x0, top, x1, bottom in bboxes:
            if x0 <= x <= x1 and top <= y <= bottom:
                return False
        return True

    try:
        return (page.filter(_outside_tables).extract_text() or "").strip()
    except Exception:
        return (page.extract_text() or "").strip()


def _pdf_page_table_sheets(page, page_num: int) -> list[tuple[str, pd.DataFrame]]:
    sheets: list[tuple[str, pd.DataFrame]] = []
    for table_idx, table in enumerate(page.extract_tables() or [], start=1):
        if not table or len(table) < 2:
            continue
        headers = [str(c or "").strip() or f"Column_{i + 1}" for i, c in enumerate(table[0])]
        rows = table[1:]
        if not rows:
            continue
        df = pd.DataFrame(rows, columns=headers)
        sheets.append((f"Page {page_num} Table {table_idx}", df))
    return sheets


def _yield_pdf_prose_sections(name: str, prose_parts: list[str]) -> Generator[tuple[str, dict], None, None]:
    total = len(prose_parts)
    for idx, section in enumerate(prose_parts, start=1):
        yield section, {
            "source": name,
            "type": "pdf",
            "page": idx,
            "total": total,
        }


def _parse_pdf(filepath: str) -> Generator[tuple[str, dict], None, None]:
    """PDF: extract tables via pdfplumber when available; remaining text as prose sections."""
    mode = _pdf_table_mode()
    if mode == "markitdown_only":
        yield from _parse_prose(filepath)
        return
    try:
        import pdfplumber
    except ImportError:
        log.warning(
            "  pdfplumber not installed — falling back to MarkItDown for PDF. "
            "Install pdfplumber or set INGEST_PDF_TABLE_MODE=markitdown_only."
        )
        yield from _parse_prose(filepath)
        return
    name = os.path.basename(filepath)
    ext = ".pdf"
    table_count = 0
    prose_parts: list[str] = []
    try:
        with pdfplumber.open(filepath) as pdf:
            for page_num, page in enumerate(pdf.pages, start=1):
                for sheet_label, df in _pdf_page_table_sheets(page, page_num):
                    yield from yield_sheet_chunks(name, ext, {sheet_label: df})
                    table_count += 1
                page_text = _page_text_excluding_tables(page)
                if page_text and len(page_text) >= 40:
                    prose_parts.append(page_text)
    except Exception as exc:
        log.error("  [ERROR] pdfplumber failed on %s: %s", name, exc)
        yield from _parse_prose(filepath)
        return
    if table_count:
        log.info("    PDF %s: %d table(s) via pdfplumber", name, table_count)
    if prose_parts:
        yield from _yield_pdf_prose_sections(name, prose_parts)
    elif table_count == 0:
        yield from _parse_prose(filepath)


# ── Prose path (MarkItDown) ────────────────────────────────────────────────────

def _parse_prose(filepath: str) -> Generator[tuple[str, dict], None, None]:
    """Prose ingestion for PDF, DOCX, PPTX, TXT, HTML, XML, MD."""
    name = os.path.basename(filepath)
    ext = Path(filepath).suffix.lower()
    try:
        result = _md_converter.convert(filepath)
        text = (result.text_content or "").strip()
    except Exception as e:
        log.error("  [ERROR] MarkItDown failed on %s: %s", name, e)
        return
    if not text:
        log.warning("  [WARN] No text extracted from: %s", name)
        return
    sections = [s.strip() for s in text.split("\n---\n") if s.strip()]
    if ext == ".pdf" and len(sections) <= 1:
        page_splits = [s.strip() for s in text.split("\f") if s.strip()]
        if len(page_splits) > 1:
            sections = page_splits
        else:
            log.warning(
                "  [PDF] %s: no page boundaries detected via MarkItDown — "
                "entire document treated as one section (page=1). "
                "Install pdfplumber for accurate per-page extraction.",
                name,
            )
    if not sections:
        sections = [text]
    for idx, section in enumerate(sections, start=1):
        if len(section) < 40:
            continue
        yield section, {
            "source": name,
            "type": ext.lstrip("."),
            "page": idx,
            "total": len(sections),
        }


# ── Public interface ───────────────────────────────────────────────────────────

def parse_file(filepath: str) -> Generator[tuple[str, dict], None, None]:
    """
    Parse any supported document and yield (text, metadata) tuples.

    Dispatches via ``@register_parser`` plugins (see ``ingest.parsers.builtin``).
    Tabular (.csv, .tsv, .xlsx, .xls) yields P1 summary + P0 row chunks by default.
    Legacy Excel markdown modes: INGEST_EXCEL_MARKDOWN_MODE=pandas_gfm|markitdown.
    """
    from local_rag.ingest.parsers.dispatch import parse_via_registry

    yield from parse_via_registry(filepath)


def iter_knowledge_base(kb_dir: str) -> Generator[tuple[str, dict], None, None]:
    """Walk the knowledge_base directory and yield all parsed (text, metadata) pairs."""
    kb_path = Path(kb_dir)
    all_files = [
        f for f in kb_path.rglob("*")
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    skipped = [
        f for f in kb_path.rglob("*")
        if f.is_file() and f.suffix.lower() not in SUPPORTED_EXTENSIONS
    ]
    spreadsheet_like = {".xlsm", ".xlsb", ".ods", ".numbers"}
    for f in skipped:
        if f.suffix.lower() in spreadsheet_like:
            log.warning(
                "  [WARN] Spreadsheet extension not supported for tabular ingest: %s "
                "(supported: csv, tsv, xlsx, xlsm, xls, xlsb, ods)",
                f.name,
            )
            continue
        if f.suffix.lower() not in {".tmp", ".bak", ".lock"}:
            log.warning("  [WARN] Skipping unsupported extension: %s", f.name)
    log.info("Found %d supported file(s) in %s", len(all_files), kb_dir)
    if len(skipped) > 5:
        log.warning("  [WARN] ... and %d more unsupported file(s)", len(skipped) - 5)
    for f in all_files:
        log.info("  Parsing: %s", f.name)
        try:
            yield from parse_file(str(f))
        except Exception as e:
            log.error("  [ERROR] Failed on %s: %s", f.name, e)
