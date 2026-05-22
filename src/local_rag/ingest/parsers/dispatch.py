"""Resolve built-in and entry-point parsers for ingest."""

from __future__ import annotations

from pathlib import Path
from typing import Generator

from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
from local_rag.logger import log

_parsers_ready = False


def ensure_parsers_loaded() -> None:
    global _parsers_ready
    from local_rag.ingest.parsers.builtin import register_builtin_parsers

    register_builtin_parsers()
    if _parsers_ready:
        return
    from local_rag.plugins.discovery import load_plugins, register_builtin_plugins

    register_builtin_plugins()
    load_plugins()
    register_builtin_parsers()
    _parsers_ready = True


def parse_via_registry(filepath: str) -> Generator[tuple[str, dict], None, None]:
    """Yield (text, metadata) using the parser registry."""
    from local_rag.plugins.registry import get_parser_registry

    ensure_parsers_loaded()
    ext = Path(filepath).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        log.info(f"  [SKIP] Unsupported format: {Path(filepath).name}")
        return
    cls = get_parser_registry().get(ext)
    if cls is None:
        log.info(f"  [SKIP] No parser registered for {ext}")
        return
    parser = cls()
    for chunk in parser.parse(Path(filepath)):
        yield chunk.text, chunk.metadata
