"""Built-in providers satisfy runtime-checkable contracts (no model download)."""

from __future__ import annotations

from local_rag.contracts.llm import LLMClient
from local_rag.contracts.reranker import Reranker
from local_rag.providers.llm.openai_compat import OpenAICompatLLM
from local_rag.providers.reranker.cross_encoder import CrossEncoderReranker


def test_openai_compat_llm_satisfies_llm_contract() -> None:
    assert isinstance(OpenAICompatLLM(), LLMClient)


def test_cross_encoder_satisfies_reranker_contract() -> None:
    assert isinstance(CrossEncoderReranker(), Reranker)
