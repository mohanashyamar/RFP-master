"""LLM client protocol."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMClient(Protocol):
    """Text completion for generation and HyDE."""

    def complete(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int,
    ) -> str:
        ...

    async def complete_async(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int,
    ) -> str:
        ...

    def provider_name(self) -> str:
        ...
