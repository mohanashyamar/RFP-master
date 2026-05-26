"""Plugin registry accepts custom parsers."""

from __future__ import annotations

from pathlib import Path

from local_rag.contracts.parser import Chunk
from local_rag.plugins.decorators import register_parser
from local_rag.plugins.registry import (
    clear_registries_for_tests,
    get_enricher_registry,
    get_formatter_registry,
    get_llm_provider_registry,
    get_parser_registry,
    get_reranker_registry,
    register_parser_class,
    register_reranker_class,
)
from local_rag.providers.factory import build_reranker

from tests.test_context_builder_providers import _minimal_config


def test_register_parser_decorator() -> None:
    @register_parser(".rtf")
    class RtfParser:
        def parse(self, path: Path) -> list[Chunk]:
            return [Chunk(text="rtf", metadata={"source": str(path)})]

        def supported_extensions(self) -> frozenset[str]:
            return frozenset({".rtf"})

    reg = get_parser_registry()
    assert ".rtf" in reg
    assert reg[".rtf"] is RtfParser


def test_register_parser_class_direct() -> None:
    clear_registries_for_tests()
    class TxtParser:
        def parse(self, path: Path) -> list[Chunk]:
            return [Chunk(text="x", metadata={})]

        def supported_extensions(self) -> frozenset[str]:
            return frozenset({".txt"})

    register_parser_class(".txt", cls=TxtParser)
    assert get_parser_registry()[".txt"] is TxtParser
    clear_registries_for_tests()


def test_registry_read_accessors_return_copies() -> None:
    clear_registries_for_tests()

    class CustomReranker:
        def is_ready(self) -> bool:
            return True

        def rerank(self, query: str, hits: list, top_k: int) -> list:
            return hits[:top_k]

    register_reranker_class("custom", CustomReranker)
    reg = get_reranker_registry()
    assert reg["custom"] is CustomReranker
    reg.clear()
    assert get_reranker_registry()["custom"] is CustomReranker
    assert get_llm_provider_registry() == {}
    assert get_formatter_registry() == {}
    assert get_enricher_registry() == {}


def test_build_reranker_uses_plugin_registry(monkeypatch) -> None:
    clear_registries_for_tests()

    class PluginReranker:
        def is_ready(self) -> bool:
            return True

        def rerank(self, query: str, hits: list, top_k: int) -> list:
            return hits[:top_k]

    register_reranker_class("pluginrerank", PluginReranker)
    import local_rag.providers.factory as factory_mod

    class _Cfg:
        RERANK_PROVIDER = "pluginrerank"

    monkeypatch.setattr(factory_mod, "config", _Cfg())
    manifest = {"retrieval": {"rerank": {"provider": "cloud"}}}
    reranker = build_reranker(manifest, _minimal_config())
    assert isinstance(reranker, PluginReranker)
