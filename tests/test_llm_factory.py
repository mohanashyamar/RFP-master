"""LLM provider factory dispatches by provider name."""

from __future__ import annotations

from collections.abc import Generator

import pytest

from local_rag.plugins.registry import clear_registries_for_tests
from local_rag.providers.llm.anthropic import AnthropicLLM
from local_rag.providers.llm.factory import build_llm_provider, register_builtin_llm_providers
from local_rag.providers.llm.openai_compat import OpenAICompatLLM


@pytest.fixture(autouse=True)
def _reset_llm_registry() -> Generator[None, None, None]:
    clear_registries_for_tests()
    register_builtin_llm_providers()
    yield
    clear_registries_for_tests()


def test_builds_openai_compat_by_default() -> None:
    client = build_llm_provider("")
    assert isinstance(client, OpenAICompatLLM)


def test_builds_anthropic_provider() -> None:
    client = build_llm_provider("anthropic")
    assert isinstance(client, AnthropicLLM)


def test_unknown_provider_raises() -> None:
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        build_llm_provider("not-a-real-provider")
