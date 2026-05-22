"""Context formatting protocol."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class ContextFormatter(Protocol):
    """Format ranked hits into LLM context text."""

    def format(self, results: list[Any], budget_chars: int | None = None) -> str:
        ...
