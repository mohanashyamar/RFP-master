"""LLM client wrapping local_rag.llm."""

from __future__ import annotations

import asyncio

from local_rag import config, llm as llm_mod


class OpenAICompatLLM:
    """Delegates to existing llm module (OpenAI-compatible + Anthropic)."""

    def complete(self, *, system: str, user: str, max_tokens: int) -> str:
        return asyncio.run(
            llm_mod.generate_async(
                user,
                "",
                system=system,
                user_message=user,
                max_tokens=max_tokens,
            )
        )

    async def complete_async(self, *, system: str, user: str, max_tokens: int) -> str:
        return await llm_mod.generate_async(
            user,
            "",
            system=system,
            user_message=user,
            max_tokens=max_tokens,
        )

    def provider_name(self) -> str:
        return config.LLM_PROVIDER or "local"
