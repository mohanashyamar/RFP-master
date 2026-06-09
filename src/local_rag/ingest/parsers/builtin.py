"""Built-in document parsers registered for ingest dispatch."""

from __future__ import annotations

from pathlib import Path

from local_rag.contracts.parser import Chunk
from local_rag.plugins.decorators import register_parser


def _chunks_from_generator(generator) -> list[Chunk]:
    return [
        Chunk(text=text, metadata=dict(meta))
        for text, meta in generator
    ]


@register_parser(".csv", ".tsv", ".xlsx", ".xls", ".xlsm", ".xlsb", ".ods")
class TabularParser:
    """CSV, TSV, and Excel tabular ingestion."""

    def supported_extensions(self) -> frozenset[str]:
        return frozenset({".csv", ".tsv", ".xlsx", ".xls", ".xlsm", ".xlsb", ".ods"})

    def parse(self, path: Path) -> list[Chunk]:
        from local_rag.ingest.parse_files import _parse_tabular

        return _chunks_from_generator(_parse_tabular(str(path)))


@register_parser(".pdf")
class PdfParser:
    """PDF ingestion (pdfplumber tables + prose fallback)."""

    def supported_extensions(self) -> frozenset[str]:
        return frozenset({".pdf"})

    def parse(self, path: Path) -> list[Chunk]:
        from local_rag.ingest.parse_files import _parse_pdf

        return _chunks_from_generator(_parse_pdf(str(path)))


@register_parser(
    ".docx", ".doc", ".pptx", ".ppt", ".txt", ".md", ".html", ".htm", ".xml",
)
class ProseParser:
    """Prose documents via MarkItDown."""

    def supported_extensions(self) -> frozenset[str]:
        return frozenset({
            ".docx", ".doc", ".pptx", ".ppt", ".txt", ".md", ".html", ".htm", ".xml",
        })

    def parse(self, path: Path) -> list[Chunk]:
        from local_rag.ingest.parse_files import _parse_prose

        return _chunks_from_generator(_parse_prose(str(path)))


def register_builtin_parsers() -> None:
    """Register built-in parsers (idempotent; safe after registry clears in tests)."""
    from local_rag.plugins.registry import register_parser_class

    for ext in TabularParser().supported_extensions():
        register_parser_class(ext, cls=TabularParser)
    register_parser_class(".pdf", cls=PdfParser)
    for ext in ProseParser().supported_extensions():
        register_parser_class(ext, cls=ProseParser)
