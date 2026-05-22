"""Anthropic Messages API LLM provider."""

from __future__ import annotations

import asyncio

from local_rag import llm as llm_mod
from local_rag.llm import llm_generation_context


class AnthropicLLM:
    """LLM client that routes completions through the native Anthropic API path."""

    def complete(self, *, system: str, user: str, max_tokens: int) -> str:
        return asyncio.run(self.complete_async(system=system, user=user, max_tokens=max_tokens))

    async def complete_async(self, *, system: str, user: str, max_tokens: int) -> str:
        with llm_generation_context(provider="anthropic"):
            return await llm_mod.generate_async(
                user,
                "",
                system=system,
                user_message=user,
                max_tokens=max_tokens,
            )

    def provider_name(self) -> str:
        return "anthropic"
