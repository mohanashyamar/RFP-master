"""F8c kernel: parser plugins, provider layout, config sync."""

from __future__ import annotations

import warnings
from pathlib import Path
from unittest.mock import patch

import pytest

from local_rag.plugins.registry import clear_registries_for_tests, get_parser_registry
from local_rag.plugins.discovery import load_plugins, register_builtin_plugins


def _fresh_registry() -> None:
    clear_registries_for_tests()
    from local_rag.ingest.parsers.builtin import register_builtin_parsers

    register_builtin_parsers()


def test_builtin_parsers_register_all_supported_extensions() -> None:
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    _fresh_registry()
    registry = get_parser_registry()
    for ext in SUPPORTED_EXTENSIONS:
        assert ext in registry, f"missing parser for {ext}"


def test_load_plugins_registers_parser_entry_points() -> None:
    clear_registries_for_tests()
    register_builtin_plugins()
    load_plugins()
    assert get_parser_registry().get(".pdf") is not None
    assert get_parser_registry().get(".csv") is not None


def test_parse_file_uses_registry_dispatch(tmp_path: Path) -> None:
    from local_rag.ingest.parse_files import parse_file

    txt = tmp_path / "note.txt"
    txt.write_text("A" * 50 + "\n---\n" + "B" * 50, encoding="utf-8")
    _fresh_registry()
    chunks = list(parse_file(str(txt)))
    assert chunks
    assert chunks[0][1]["source"] == "note.txt"


def test_providers_parsers_reexport_builtin() -> None:
    from local_rag.providers.parsers import PdfParser, ProseParser, TabularParser

    assert TabularParser().supported_extensions() == frozenset({".csv", ".xlsx", ".xls"})
    assert PdfParser().supported_extensions() == frozenset({".pdf"})
    assert ".docx" in ProseParser().supported_extensions()


def test_providers_vector_store_chroma_alias() -> None:
    from local_rag.index.backend import ChromaBm25Backend
    from local_rag.providers.vector_store import ChromaVectorStoreProvider

    assert issubclass(ChromaVectorStoreProvider, ChromaBm25Backend)


def test_legacy_core_shim_warns() -> None:
    import importlib
    import sys

    name = "core"
    sys.modules.pop(name, None)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        importlib.import_module("core")
    assert any(issubclass(w.category, DeprecationWarning) for w in caught)


def test_legacy_ingestor_shim_warns() -> None:
    import importlib
    import sys

    name = "ingestor"
    sys.modules.pop(name, None)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        importlib.import_module("ingestor")
    assert any(issubclass(w.category, DeprecationWarning) for w in caught)
