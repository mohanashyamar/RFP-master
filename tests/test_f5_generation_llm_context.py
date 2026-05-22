"""generation_llm_env uses contextvar overrides instead of os.environ."""

from __future__ import annotations

import os
import threading

from local_rag.generation.config import GenerationConfig
from local_rag.generation.runtime import generation_llm_env
from local_rag.llm import _resolve_llm_connection


def test_generation_llm_env_sets_context_overrides() -> None:
    cfg = GenerationConfig(
        enabled=True,
        provider="groq",
        model="llama-3",
        credential_ref=None,
    )
    saved_provider = os.environ.get("LLM_PROVIDER")
    os.environ["LLM_PROVIDER"] = "openai"
    try:
        with generation_llm_env(cfg):
            provider, _key, model, _url = _resolve_llm_connection()
            assert provider == "groq"
            assert model == "llama-3"
        provider_after, _, model_after, _ = _resolve_llm_connection()
        assert provider_after == "openai"
        assert model_after != "llama-3" or model_after == os.getenv("LLM_MODEL", "")
    finally:
        if saved_provider is None:
            os.environ.pop("LLM_PROVIDER", None)
        else:
            os.environ["LLM_PROVIDER"] = saved_provider


def test_concurrent_generation_contexts_do_not_leak() -> None:
    results: list[str] = []
    barrier = threading.Barrier(2)

    def _worker(expected: str) -> None:
        with generation_llm_env(
            GenerationConfig(enabled=True, provider=expected, model="m"),
        ):
            barrier.wait()
            results.append(_resolve_llm_connection()[0])

    threads = [
        threading.Thread(target=_worker, args=("groq",)),
        threading.Thread(target=_worker, args=("gemini",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert set(results) == {"groq", "gemini"}
