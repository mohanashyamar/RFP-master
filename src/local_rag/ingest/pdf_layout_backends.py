"""Optional PDF layout backends (docling, fitz, pypdf) and page PNG rendering."""

from __future__ import annotations

import importlib.util
import io
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from local_rag.logger import log

if TYPE_CHECKING:
    from local_rag.ingest.pdf_layout import PdfLayoutDocument


def extract_with_fitz(
    filepath: Path,
    *,
    page_numbers: set[int] | None = None,
) -> PdfLayoutDocument:
    import fitz
    from local_rag.ingest.pdf_layout import (
        BlockType,
        PdfLayoutBlock,
        PdfLayoutDocument,
        PdfPageLayout,
        _LIST_LINE_RE,
        _is_heading_line,
        normalize_bbox,
    )

    pages: list[PdfPageLayout] = []
    heading = ""
    with fitz.open(str(filepath)) as doc:
        page_count = len(doc)
        for idx in range(page_count):
            page_num = idx + 1
            if page_numbers is not None and page_num not in page_numbers:
                continue
            page = doc[idx]
            w, h = float(page.rect.width or 612.0), float(page.rect.height or 792.0)
            text_blocks = [b for b in (page.get_text("dict") or {}).get("blocks", []) if b.get("type") == 0]
            sizes = [
                float(s.get("size", 10.0))
                for b in text_blocks
                for ln in b.get("lines", [])
                for s in ln.get("spans", [])
                if s.get("text", "").strip()
            ]
            median = sorted(sizes)[len(sizes) // 2] if sizes else 10.0
            blocks: list[PdfLayoutBlock] = []
            for blk in text_blocks:
                spans = [s for ln in blk.get("lines", []) for s in ln.get("spans", [])]
                text = "\n".join(
                    "".join(s.get("text", "") for s in ln.get("spans", [])).strip()
                    for ln in blk.get("lines", [])
                ).strip()
                if not text:
                    continue
                avg_size = sum(float(s.get("size", 10.0)) for s in spans) / len(spans) if spans else 10.0
                is_bold = any(bool(int(s.get("flags", 0)) & 16) for s in spans)
                bx0, by0, bx1, by1 = blk.get("bbox", (0, 0, w, h))
                bbox = normalize_bbox(page_num, bx0, by0, bx1, by1, w, h)
                if _is_heading_line(text, font_size=avg_size, median_size=median, is_bold=is_bold):
                    heading = text
                    btype: BlockType = "heading"
                    md = f"## {text}"
                elif _LIST_LINE_RE.match(text):
                    btype, md = "list", text
                else:
                    btype, md = "paragraph", text
                blocks.append(PdfLayoutBlock(page_num, btype, text, md, (bbox,), heading))
            pages.append(
                PdfPageLayout(
                    page_num, w, h, tuple(blocks), (), "\n\n".join(b.markdown for b in blocks).strip()
                )
            )
    return PdfLayoutDocument(filepath.name, "fitz", page_count, tuple(pages))


def extract_with_pypdf(
    filepath: Path,
    *,
    page_numbers: set[int] | None = None,
) -> PdfLayoutDocument:
    from pypdf import PdfReader
    from local_rag.ingest.pdf_layout import (
        PdfLayoutBlock,
        PdfLayoutDocument,
        PdfPageLayout,
        normalize_bbox,
    )

    reader = PdfReader(str(filepath))
    pages: list[PdfPageLayout] = []
    for idx, page in enumerate(reader.pages):
        page_num = idx + 1
        if page_numbers is not None and page_num not in page_numbers:
            continue
        w, h = float(page.mediabox.width or 612.0), float(page.mediabox.height or 792.0)
        lines: list[tuple[float, float, str]] = []

        def _visitor(text: str, _cm: Any, tm: Any, _fd: Any, _fs: float) -> None:
            cleaned = (text or "").strip()
            if cleaned:
                x = float(tm[4]) if tm and len(tm) > 4 else 0.0
                y = float(tm[5]) if tm and len(tm) > 5 else 0.0
                lines.append((x, h - y, cleaned))

        page.extract_text(visitor_text=_visitor)
        blocks = [
            PdfLayoutBlock(
                page_num,
                "paragraph",
                txt,
                txt,
                (normalize_bbox(page_num, x, max(0.0, yt - 12.0), min(w, x + max(40.0, len(txt) * 6.0)), yt, w, h),),
            )
            for x, yt, txt in lines
        ]
        pages.append(PdfPageLayout(page_num, w, h, tuple(blocks), (), "\n".join(b.text for b in blocks)))
    return PdfLayoutDocument(filepath.name, "pypdf", len(reader.pages), tuple(pages))


def extract_with_docling(
    filepath: Path,
    *,
    page_numbers: set[int] | None = None,
) -> PdfLayoutDocument:
    from local_rag.runtime.model_download_guard import docling_allowed, download_disabled_message

    if not docling_allowed():
        raise RuntimeError(download_disabled_message("docling layout models"))
    from docling.document_converter import DocumentConverter
    from local_rag.ingest.pdf_layout import (
        BlockType,
        PdfLayoutBlock,
        PdfLayoutDocument,
        PdfPageLayout,
        normalize_bbox,
    )

    doc = DocumentConverter().convert(str(filepath)).document
    dims = {
        int(pno): (
            float(getattr(getattr(p, "size", None), "width", 612.0) or 612.0),
            float(getattr(getattr(p, "size", None), "height", 792.0) or 792.0),
        )
        for pno, p in getattr(doc, "pages", {}).items()
    }
    page_count = max(dims.keys(), default=1)
    by_page: dict[int, list[PdfLayoutBlock]] = {}
    heading = ""
    for item, _level in doc.iterate_items():
        prov_list = getattr(item, "prov", None) or []
        pno = int(prov_list[0].page_no) if prov_list else 1
        if page_numbers is not None and pno not in page_numbers:
            continue
        w, h = dims.get(pno, (612.0, 792.0))
        bboxes = tuple(
            normalize_bbox(pno, p.bbox.l, h - p.bbox.t, p.bbox.r, h - p.bbox.b, w, h)
            for p in prov_list
            if getattr(p, "bbox", None) is not None
        )
        label = str(getattr(item, "label", "")).lower()
        text = str(getattr(item, "text", "") or "").strip()
        if "table" in label and hasattr(item, "export_to_markdown"):
            md = str(item.export_to_markdown() or "").strip()
            btype: BlockType = "table"
            text = text or md
        elif "heading" in label or "title" in label:
            heading = text
            btype, md = "heading", f"## {text}" if text else ""
        elif "list" in label:
            btype, md = "list", text
        else:
            btype, md = "paragraph", text
        if md:
            by_page.setdefault(pno, []).append(PdfLayoutBlock(pno, btype, text, md, bboxes, heading))
    pages = tuple(
        PdfPageLayout(
            pno,
            dims.get(pno, (612.0, 792.0))[0],
            dims.get(pno, (612.0, 792.0))[1],
            tuple(by_page.get(pno, ())),
            (),
            "\n\n".join(b.markdown for b in by_page.get(pno, ())),
        )
        for pno in range(1, page_count + 1)
        if page_numbers is None or pno in page_numbers
    )
    return PdfLayoutDocument(filepath.name, "docling", page_count, pages)


def render_pdf_page_png(filepath: str | Path, page_number: int, *, dpi: int = 144) -> bytes | None:
    """Render a 1-indexed PDF page to PNG bytes using fitz, pypdfium2, or pdftoppm."""
    path = Path(filepath)
    if page_number < 1 or not path.is_file():
        return None
    if importlib.util.find_spec("fitz") is not None:
        try:
            import fitz

            with fitz.open(str(path)) as doc:
                if page_number > len(doc):
                    return None
                return bytes(doc[page_number - 1].get_pixmap(dpi=dpi).tobytes("png"))
        except Exception as exc:
            log.warning("fitz page render failed for %s p.%d: %s", path.name, page_number, exc)
    if importlib.util.find_spec("pypdfium2") is not None:
        try:
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(str(path))
            try:
                if page_number > len(pdf):
                    return None
                buf = io.BytesIO()
                pdf[page_number - 1].render(scale=dpi / 72.0).to_pil().save(buf, format="PNG")
                return buf.getvalue()
            finally:
                pdf.close()
        except Exception as exc:
            log.warning("pypdfium2 page render failed for %s p.%d: %s", path.name, page_number, exc)
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        try:
            with tempfile.TemporaryDirectory(prefix="rag-pdf-preview-") as tmpdir:
                prefix = str(Path(tmpdir) / "page")
                proc = subprocess.run(
                    [
                        pdftoppm,
                        "-png",
                        "-r",
                        str(int(dpi)),
                        "-f",
                        str(int(page_number)),
                        "-l",
                        str(int(page_number)),
                        "-singlefile",
                        str(path),
                        prefix,
                    ],
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
                out_png = Path(f"{prefix}.png")
                if proc.returncode == 0 and out_png.is_file():
                    return out_png.read_bytes()
        except Exception as exc:
            log.warning("pdftoppm render failed for %s p.%d: %s", path.name, page_number, exc)
    return None


def extract_pdf_preview_page(filepath: str | Path, page_number: int) -> PdfLayoutDocument:
    """Fast single-page layout extraction for interactive citation previews.

    Never invokes Docling (which converts the whole document synchronously and may
    fetch layout models). Uses pdfplumber, then fitz, then pypdf for the one page.
    """
    from local_rag.ingest.pdf_layout import extract_pdf_layout

    path = Path(filepath)
    page = max(1, int(page_number))
    for backend in ("pdfplumber", "fitz", "pypdf"):
        if importlib.util.find_spec(backend) is None:
            continue
        try:
            layout = extract_pdf_layout(path, backend=backend, page_numbers={page})
        except Exception as exc:
            log.warning("Preview backend %s failed for %s p.%d: %s", backend, path.name, page, exc)
            continue
        if layout.backend != "fallback":
            return layout
    from local_rag.ingest.pdf_layout import PdfLayoutDocument

    return PdfLayoutDocument(path.name, "fallback", 0, ())
