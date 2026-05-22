"""OpenAICompatLLM honors LLMClient contract parameters."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.providers.llm.openai_compat import OpenAICompatLLM


async def _fake_generate_async(
    question: str,
    context: str,
    *,
    system: str | None = None,
    user_message: str | None = None,
    max_tokens: int | None = None,
    temperature: float | None = None,
) -> str:
    _fake_generate_async.last_call = {
        "question": question,
        "context": context,
        "system": system,
        "user_message": user_message,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    return "ok"


def test_complete_forwards_system_user_and_max_tokens() -> None:
    with patch(
        "local_rag.providers.llm.openai_compat.llm_mod.generate_async",
        _fake_generate_async,
    ):
        result = OpenAICompatLLM().complete(
            system="sys-prompt",
            user="user-msg",
            max_tokens=512,
        )
    assert result == "ok"
    call = _fake_generate_async.last_call
    assert call["question"] == "user-msg"
    assert call["context"] == ""
    assert call["system"] == "sys-prompt"
    assert call["user_message"] == "user-msg"
    assert call["max_tokens"] == 512


def test_complete_async_forwards_system_user_and_max_tokens() -> None:
    import asyncio

    with patch(
        "local_rag.providers.llm.openai_compat.llm_mod.generate_async",
        _fake_generate_async,
    ):
        result = asyncio.run(
            OpenAICompatLLM().complete_async(
                system="sys-prompt",
                user="user-msg",
                max_tokens=256,
            )
        )
    assert result == "ok"
    call = _fake_generate_async.last_call
    assert call["system"] == "sys-prompt"
    assert call["user_message"] == "user-msg"
    assert call["max_tokens"] == 256
