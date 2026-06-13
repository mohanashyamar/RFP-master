"""Resolve built-in and entry-point parsers for ingest."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Generator

from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
from local_rag.logger import log

_parsers_ready = False
_parsers_lock = threading.Lock()


def ensure_parsers_loaded() -> None:
    global _parsers_ready
    with _parsers_lock:
        if _parsers_ready:
            return
        from local_rag.ingest.parsers.builtin import register_builtin_parsers
        from local_rag.plugins.discovery import load_plugins, register_builtin_plugins

        register_builtin_parsers()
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
        log.info("  [SKIP] Unsupported format: %s", Path(filepath).name)
        return
    cls = get_parser_registry().get(ext)
    if cls is None:
        log.info("  [SKIP] No parser registered for %s", ext)
        return
    from local_rag.plugins.errors import PluginContractViolation

    parser = cls()
    for chunk in parser.parse(Path(filepath)):
        text = getattr(chunk, "text", None)
        metadata = getattr(chunk, "metadata", None)
        if not isinstance(text, str):
            raise PluginContractViolation(
                f"Parser {cls.__name__} returned non-str text for {filepath!r}",
            )
        if not isinstance(metadata, dict):
            raise PluginContractViolation(
                f"Parser {cls.__name__} returned non-dict metadata for {filepath!r}",
            )
        yield text, metadata
