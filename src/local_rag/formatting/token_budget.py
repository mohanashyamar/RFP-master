"""Model-aware token counting for generation context budgets."""

from __future__ import annotations

import os
from typing import Any


def count_tokens(text: str, *, model: str | None = None) -> int:
    """Count tokens using tiktoken when available; otherwise chars/4 heuristic."""
    payload = text or ""
    if not payload:
        return 0
    try:
        import tiktoken

        if model:
            try:
                encoding = tiktoken.encoding_for_model(model)
            except KeyError:
                encoding = tiktoken.get_encoding("cl100k_base")
        else:
            encoding = tiktoken.get_encoding("cl100k_base")
        return len(encoding.encode(payload))
    except Exception:
        return max(1, len(payload) // 4)


def default_max_context_tokens() -> int:
    raw = os.getenv("LLM_MAX_CONTEXT_TOKENS", "").strip()
    if raw:
        try:
            return max(512, int(raw))
        except ValueError:
            pass
    from local_rag import config

    output_tokens = int(getattr(config, "LLM_MAX_OUTPUT_TOKENS", 8192))
    return min(32_000, max(4_096, output_tokens * 2))


def default_max_context_chars() -> int:
    """Backward-compatible char budget derived from token budget."""
    return min(24_000, max(4_000, default_max_context_tokens() * 3))


def trim_results_to_token_budget(
    results: list[Any],
    *,
    formatter,
    max_tokens: int | None = None,
    model: str | None = None,
) -> list[Any]:
    """Keep highest-scoring results that fit within the token budget."""
    if not results:
        return []
    budget = max_tokens if max_tokens is not None else default_max_context_tokens()
    ordered = sorted(
        results,
        key=lambda row: getattr(row, "rerank_score", 0) or getattr(row, "vector_score", 0) or 0,
        reverse=True,
    )
    trimmed: list[Any] = []
    used = count_tokens(formatter.format([]), model=model)
    for row in ordered:
        trial = trimmed + [row]
        trial_text = formatter.format(trial)
        trial_tokens = count_tokens(trial_text, model=model)
        if trial_tokens > budget and trimmed:
            break
        trimmed = trial
        used = trial_tokens
    if not trimmed and ordered:
        trimmed = [ordered[0]]
    _ = used
    return trimmed
