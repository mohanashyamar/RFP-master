"""Per-request token usage accumulation for cost attribution."""

from __future__ import annotations

import contextvars
from dataclasses import dataclass, field


def estimate_tokens(text: str) -> int:
    """Conservative token estimate when provider usage is unavailable."""
    raw = text or ""
    if not raw:
        return 0
    return max(1, len(raw) // 4)


@dataclass
class UsageTotals:
    embed_tokens: int = 0
    rerank_tokens: int = 0
    llm_input_tokens: int = 0
    llm_output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.embed_tokens + self.rerank_tokens + self.llm_input_tokens + self.llm_output_tokens

    def to_dict(self) -> dict[str, int]:
        return {
            "embed_tokens": self.embed_tokens,
            "rerank_tokens": self.rerank_tokens,
            "llm_input_tokens": self.llm_input_tokens,
            "llm_output_tokens": self.llm_output_tokens,
            "total_tokens": self.total_tokens,
        }


@dataclass
class UsageAccumulator:
    totals: UsageTotals = field(default_factory=UsageTotals)

    def record_embed(self, *, texts: list[str], reported_tokens: int | None = None) -> None:
        if reported_tokens is not None and reported_tokens > 0:
            self.totals.embed_tokens += reported_tokens
            return
        self.totals.embed_tokens += sum(estimate_tokens(text) for text in texts)

    def record_rerank(self, *, query: str, documents: list[str], reported_tokens: int | None = None) -> None:
        if reported_tokens is not None and reported_tokens > 0:
            self.totals.rerank_tokens += reported_tokens
            return
        total_chars = query + "".join(documents)
        self.totals.rerank_tokens += estimate_tokens(total_chars)

    def record_llm(
        self,
        *,
        input_text: str,
        output_text: str,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        self.totals.llm_input_tokens += input_tokens if input_tokens is not None else estimate_tokens(input_text)
        self.totals.llm_output_tokens += output_tokens if output_tokens is not None else estimate_tokens(output_text)


_usage_var: contextvars.ContextVar[UsageAccumulator | None] = contextvars.ContextVar(
    "usage_accumulator",
    default=None,
)


def bind_usage_accumulator(accumulator: UsageAccumulator | None) -> contextvars.Token:
    return _usage_var.set(accumulator)


def reset_usage_accumulator(token: contextvars.Token) -> None:
    _usage_var.reset(token)


def get_usage_accumulator(create: bool = False) -> UsageAccumulator | None:
    current = _usage_var.get()
    if current is not None:
        return current
    if not create:
        return None
    created = UsageAccumulator()
    _usage_var.set(created)
    return created


def snapshot_usage() -> UsageTotals:
    current = _usage_var.get()
    if current is None:
        return UsageTotals()
    return UsageTotals(
        embed_tokens=current.totals.embed_tokens,
        rerank_tokens=current.totals.rerank_tokens,
        llm_input_tokens=current.totals.llm_input_tokens,
        llm_output_tokens=current.totals.llm_output_tokens,
    )
