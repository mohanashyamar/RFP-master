"""Layout-aware PDF extraction with normalized bounding boxes and Markdown tables.

Automatically selects the best installed backend with zero licensing cost:
  1. docling (if installed)
  2. fitz / PyMuPDF (if installed)
  3. pdfplumber (installed by default)
  4. pypdf (if installed)
  5. Pure-Python deterministic fallback

All bounding boxes are normalized to 0.0..1.0 relative to page width/height
in top-left origin coordinates so frontend overlays scale cleanly at any zoom.
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from local_rag.ingest.pdf_layout_backends import (
    extract_with_docling,
    extract_with_fitz,
    extract_with_pypdf,
    render_pdf_page_png,
)
from local_rag.logger import log

__all__ = [
    "BlockType",
    "NormalizedBBox",
    "PdfExtractedTable",
    "PdfLayoutBlock",
    "PdfLayoutDocument",
    "PdfPageLayout",
    "detect_pdf_layout_backend",
    "extract_pdf_layout",
    "format_markdown_table",
    "normalize_bbox",
    "parse_bboxes_metadata",
    "render_pdf_page_png",
    "serialize_bboxes_metadata",
]

BlockType = Literal["heading", "paragraph", "table", "list"]

_LIST_LINE_RE = re.compile(r"^(?:[-*•▪◦‣–—]|\d+[.)]|[a-zA-Z][.)])\s+")
_MAX_BBOXES_PER_CHUNK = 32


@dataclass(frozen=True)
class NormalizedBBox:
    """Page-relative bounding box in top-left origin coordinates (0.0..1.0)."""

    page: int
    x0: float
    y0: float
    x1: float
    y1: float

    def to_dict(self) -> dict[str, int | float]:
        return {
            "page": int(self.page),
            "x0": round(self.x0, 4),
            "y0": round(self.y0, 4),
            "x1": round(self.x1, 4),
            "y1": round(self.y1, 4),
        }


@dataclass(frozen=True)
class PdfLayoutBlock:
    """A structured content block extracted from a PDF page."""

    page: int
    block_type: BlockType
    text: str
    markdown: str
    bboxes: tuple[NormalizedBBox, ...]
    section_heading: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "block_type": self.block_type,
            "text": self.text,
            "markdown": self.markdown,
            "bboxes": [b.to_dict() for b in self.bboxes],
            "section_heading": self.section_heading,
        }


@dataclass(frozen=True)
class PdfExtractedTable:
    """A structured table extracted from a PDF page."""

    page: int
    index: int
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    markdown: str
    bbox: NormalizedBBox | None
    section_heading: str = ""


@dataclass(frozen=True)
class PdfPageLayout:
    """Extracted layout for a single 1-indexed PDF page."""

    page: int
    width: float
    height: float
    blocks: tuple[PdfLayoutBlock, ...]
    tables: tuple[PdfExtractedTable, ...]
    text: str


@dataclass(frozen=True)
class PdfLayoutDocument:
    """Extracted layout across one or more pages of a PDF document."""

    source: str
    backend: str
    page_count: int
    pages: tuple[PdfPageLayout, ...]


def _clamp01(value: float) -> float:
    return 0.0 if not math.isfinite(value) else max(0.0, min(1.0, float(value)))


def normalize_bbox(
    page: int, x0: float, y0: float, x1: float, y1: float, page_width: float, page_height: float
) -> NormalizedBBox:
    """Normalize PDF page coordinates to 0.0..1.0 top-left space."""
    w = float(page_width) if page_width and page_width > 0 else 1.0
    h = float(page_height) if page_height and page_height > 0 else 1.0
    nx0, nx1 = _clamp01(min(x0, x1) / w), _clamp01(max(x0, x1) / w)
    ny0, ny1 = _clamp01(min(y0, y1) / h), _clamp01(max(y0, y1) / h)
    if nx1 <= nx0:
        nx1 = min(1.0, round(nx0 + 0.005, 4))
    if ny1 <= ny0:
        ny1 = min(1.0, round(ny0 + 0.005, 4))
    return NormalizedBBox(max(1, int(page)), round(nx0, 4), round(ny0, 4), round(nx1, 4), round(ny1, 4))


def format_markdown_table(rows: Sequence[Sequence[Any]]) -> str:
    """Format a 2D table as a clean GitHub-Flavored Markdown pipe table."""
    cleaned: list[list[str]] = []
    for row in rows:
        if not row:
            continue
        cells = [re.sub(r"\s+", " ", str(c or "")).strip().replace("|", "\\|") for c in row]
        if any(cells):
            cleaned.append(cells)
    if not cleaned:
        return ""
    cols = max(len(r) for r in cleaned)
    padded = [r + [""] * (cols - len(r)) for r in cleaned]
    headers = [cell or f"Column {idx + 1}" for idx, cell in enumerate(padded[0])]
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * cols) + " |"]
    lines.extend("| " + " | ".join(r) + " |" for r in padded[1:])
    return "\n".join(lines)


def _coerce_bbox_dict(item: dict[str, Any]) -> dict[str, int | float] | None:
    try:
        page = max(1, int(item.get("page", 1)))
        x0, y0 = _clamp01(float(item["x0"])), _clamp01(float(item["y0"]))
        x1, y1 = _clamp01(float(item["x1"])), _clamp01(float(item["y1"]))
    except (KeyError, TypeError, ValueError):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return {"page": page, "x0": round(x0, 4), "y0": round(y0, 4), "x1": round(x1, 4), "y1": round(y1, 4)}


def serialize_bboxes_metadata(bboxes: Sequence[NormalizedBBox | dict[str, Any]]) -> str:
    """Serialize normalized bounding boxes into compact JSON for vectorstore metadata."""
    normalized: list[dict[str, int | float]] = []
    for item in bboxes[:_MAX_BBOXES_PER_CHUNK]:
        if isinstance(item, NormalizedBBox):
            normalized.append(item.to_dict())
        elif isinstance(item, dict):
            parsed = _coerce_bbox_dict(item)
            if parsed is not None:
                normalized.append(parsed)
    return json.dumps(normalized, separators=(",", ":")) if normalized else ""


def parse_bboxes_metadata(raw: Any) -> list[dict[str, int | float]]:
    """Parse bboxes metadata from either JSON string or list of dicts/objects."""
    if not raw:
        return []
    items: Any = raw
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped.startswith("["):
            return []
        try:
            items = json.loads(stripped)
        except json.JSONDecodeError:
            return []
    if not isinstance(items, (list, tuple)):
        return []
    out: list[dict[str, int | float]] = []
    for item in items[:_MAX_BBOXES_PER_CHUNK]:
        if isinstance(item, NormalizedBBox):
            out.append(item.to_dict())
        elif isinstance(item, dict):
            parsed = _coerce_bbox_dict(item)
            if parsed is not None:
                out.append(parsed)
    return out


def detect_pdf_layout_backend() -> str:
    """Return the highest-priority installed PDF layout backend."""
    from local_rag.runtime.model_download_guard import docling_allowed

    for name in ("docling", "fitz", "pdfplumber", "pypdf"):
        if name == "docling" and not docling_allowed():
            continue
        if importlib.util.find_spec(name) is not None:
            return name
    return "fallback"


def _is_heading_line(text: str, *, font_size: float, median_size: float, is_bold: bool) -> bool:
    stripped = text.strip()
    if not stripped or len(stripped) > 140 or stripped.endswith(".") or _LIST_LINE_RE.match(stripped):
        return False
    if median_size > 0 and font_size >= median_size * 1.15:
        return True
    return bool(is_bold and len(stripped.split()) <= 12 and font_size >= median_size * 0.98)


def _point_in_any_box(x: float, y: float, boxes: Sequence[tuple[float, float, float, float]]) -> bool:
    return any(bx0 - 1.0 <= x <= bx1 + 1.0 and by0 - 1.0 <= y <= by1 + 1.0 for bx0, by0, bx1, by1 in boxes)


def _finalize_line(words: list[dict[str, Any]]) -> dict[str, Any]:
    ordered = sorted(words, key=lambda w: float(w["x0"]))
    text = " ".join(str(w.get("text", "")).strip() for w in ordered if str(w.get("text", "")).strip())
    sizes = [float(w["size"]) for w in ordered if w.get("size")]
    fonts = [str(w.get("fontname", "")).lower() for w in ordered]
    is_bold = bool(fonts) and sum("bold" in f or "heavy" in f for f in fonts) >= (len(fonts) / 2)
    return {
        "text": text,
        "x0": min(float(w["x0"]) for w in ordered),
        "top": min(float(w["top"]) for w in ordered),
        "x1": max(float(w["x1"]) for w in ordered),
        "bottom": max(float(w["bottom"]) for w in ordered),
        "size": sum(sizes) / len(sizes) if sizes else 10.0,
        "is_bold": is_bold,
    }


def _group_words_into_lines(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not words:
        return []
    ordered = sorted(words, key=lambda w: (round(float(w["top"]) / 3.0), float(w["x0"])))
    lines: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    current_top = float(ordered[0]["top"])
    for word in ordered:
        top = float(word["top"])
        if current and abs(top - current_top) > 4.5:
            lines.append(_finalize_line(current))
            current, current_top = [word], top
        else:
            current.append(word)
            current_top = (current_top + top) / 2.0
    if current:
        lines.append(_finalize_line(current))
    return lines


def _blocks_from_lines(
    lines: list[dict[str, Any]], *, page_num: int, width: float, height: float, current_heading: str
) -> tuple[list[PdfLayoutBlock], str]:
    if not lines:
        return [], current_heading
    sorted_sizes = sorted(float(line["size"]) for line in lines)
    median_size = sorted_sizes[len(sorted_sizes) // 2]
    blocks: list[PdfLayoutBlock] = []
    heading = current_heading
    para_lines: list[dict[str, Any]] = []
    para_kind: BlockType = "paragraph"

    def _flush() -> None:
        nonlocal para_lines
        if not para_lines:
            return
        text = "\n".join(item["text"] for item in para_lines)
        bbox = normalize_bbox(
            page_num,
            min(i["x0"] for i in para_lines),
            min(i["top"] for i in para_lines),
            max(i["x1"] for i in para_lines),
            max(i["bottom"] for i in para_lines),
            width,
            height,
        )
        blocks.append(PdfLayoutBlock(page_num, para_kind, text, text, (bbox,), heading))
        para_lines = []

    for line in lines:
        text = line["text"].strip()
        if not text:
            continue
        if _is_heading_line(text, font_size=float(line["size"]), median_size=median_size, is_bold=bool(line["is_bold"])):
            _flush()
            heading = text
            bbox = normalize_bbox(page_num, line["x0"], line["top"], line["x1"], line["bottom"], width, height)
            blocks.append(PdfLayoutBlock(page_num, "heading", text, f"## {text}", (bbox,), heading))
            continue
        line_kind: BlockType = "list" if _LIST_LINE_RE.match(text) else "paragraph"
        if para_lines:
            prev = para_lines[-1]
            gap = float(line["top"]) - float(prev["bottom"])
            line_h = max(8.0, float(prev["bottom"]) - float(prev["top"]))
            if line_kind != para_kind or gap > line_h * 1.15:
                _flush()
        para_kind = line_kind
        para_lines.append(line)
    _flush()
    return blocks, heading


def _extract_pdfplumber_page(page: Any, *, page_num: int, current_heading: str) -> tuple[PdfPageLayout, str]:
    width = float(getattr(page, "width", 0.0) or 612.0)
    height = float(getattr(page, "height", 0.0) or 792.0)
    try:
        raw_tables = list(page.find_tables() or [])
    except Exception:
        raw_tables = []

    table_boxes: list[tuple[float, float, float, float]] = []
    extracted_tables: list[PdfExtractedTable] = []
    table_blocks: list[tuple[float, PdfLayoutBlock]] = []

    for tbl_idx, tbl in enumerate(raw_tables, start=1):
        rows = tbl.extract() or []
        non_empty = [r for r in rows if r and any(str(c or "").strip() for c in r)]
        if len(non_empty) < 2:
            continue
        raw_bbox = getattr(tbl, "bbox", None)
        norm_bbox: NormalizedBBox | None = None
        top_y = 0.0
        if raw_bbox and len(raw_bbox) == 4:
            bx0, by0, bx1, by1 = (float(v) for v in raw_bbox)
            table_boxes.append((bx0, by0, bx1, by1))
            norm_bbox = normalize_bbox(page_num, bx0, by0, bx1, by1, width, height)
            top_y = by0
        headers = tuple(re.sub(r"\s+", " ", str(c or "")).strip() or f"Column_{i + 1}" for i, c in enumerate(non_empty[0]))
        data_rows = tuple(tuple(re.sub(r"\s+", " ", str(c or "")).strip() for c in row) for row in non_empty[1:])
        md_table = format_markdown_table(non_empty)
        extracted_tables.append(PdfExtractedTable(page_num, tbl_idx, headers, data_rows, md_table, norm_bbox, current_heading))
        table_blocks.append((top_y, PdfLayoutBlock(page_num, "table", md_table, md_table, (norm_bbox,) if norm_bbox else (), current_heading)))

    words = page.extract_words(extra_attrs=["size", "fontname"]) or []
    prose_words = [
        w for w in words
        if not _point_in_any_box((float(w["x0"]) + float(w["x1"])) / 2.0, (float(w["top"]) + float(w["bottom"])) / 2.0, table_boxes)
    ]
    prose_blocks, next_heading = _blocks_from_lines(
        _group_words_into_lines(prose_words), page_num=page_num, width=width, height=height, current_heading=current_heading
    )

    ordered: list[tuple[float, PdfLayoutBlock]] = [(b.bboxes[0].y0 * height if b.bboxes else 0.0, b) for b in prose_blocks]
    ordered.extend(table_blocks)
    ordered.sort(key=lambda pair: pair[0])

    final_blocks: list[PdfLayoutBlock] = []
    running = current_heading
    for _y, block in ordered:
        if block.block_type == "heading":
            running = block.text
            final_blocks.append(block)
        elif block.section_heading != running:
            final_blocks.append(PdfLayoutBlock(block.page, block.block_type, block.text, block.markdown, block.bboxes, running))
        else:
            final_blocks.append(block)

    page_text = "\n\n".join(b.markdown for b in final_blocks if b.markdown).strip() or (page.extract_text() or "").strip()
    return PdfPageLayout(page_num, width, height, tuple(final_blocks), tuple(extracted_tables), page_text), next_heading or running


def _extract_with_pdfplumber(filepath: Path, *, page_numbers: set[int] | None = None) -> PdfLayoutDocument:
    import pdfplumber

    pages: list[PdfPageLayout] = []
    heading = ""
    with pdfplumber.open(str(filepath)) as pdf:
        page_count = len(pdf.pages)
        for page_num, page in enumerate(pdf.pages, start=1):
            if page_numbers is not None and page_num not in page_numbers:
                continue
            layout, heading = _extract_pdfplumber_page(page, page_num=page_num, current_heading=heading)
            pages.append(layout)
    return PdfLayoutDocument(filepath.name, "pdfplumber", page_count, tuple(pages))


def extract_pdf_layout(
    filepath: str | Path, *, backend: str | None = None, page_numbers: set[int] | None = None
) -> PdfLayoutDocument:
    """Extract structured blocks, Markdown tables, and normalized bounding boxes from a PDF."""
    path = Path(filepath)
    chosen = (backend or detect_pdf_layout_backend()).strip().lower()
    extractors = {
        "docling": extract_with_docling,
        "fitz": extract_with_fitz,
        "pdfplumber": _extract_with_pdfplumber,
        "pypdf": extract_with_pypdf,
    }
    from local_rag.runtime.model_download_guard import docling_allowed

    order = [chosen] + [name for name in ("pdfplumber", "fitz", "pypdf") if name != chosen]
    for candidate in order:
        fn = extractors.get(candidate)
        if fn is None or importlib.util.find_spec(candidate) is None:
            continue
        if candidate == "docling" and not docling_allowed():
            log.info("Skipping Docling layout backend: models not cached and automatic downloads disabled.")
            continue
        try:
            return fn(path, page_numbers=page_numbers)
        except Exception as exc:
            log.warning("PDF layout backend %s failed for %s: %s", candidate, path.name, exc)
    return PdfLayoutDocument(path.name, "fallback", 0, ())
