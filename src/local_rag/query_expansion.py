"""
Local-only query expansion for hybrid search and reranking.

No network, no LLM, no cloud imports. Synonym map + length-aware focus phrases.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

_STOPWORDS = frozenset({
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with",
    "by", "from", "as", "is", "are", "was", "were", "be", "been", "being", "have", "has",
    "had", "do", "does", "did", "will", "would", "could", "should", "may", "might", "must",
    "can", "this", "that", "these", "those", "it", "its", "we", "you", "your", "our", "they",
    "their", "what", "which", "who", "whom", "how", "when", "where", "why", "all", "any",
    "each", "few", "more", "most", "other", "some", "such", "no", "nor", "not", "only", "own",
    "same", "so", "than", "too", "very", "just", "also", "about", "into", "through", "during",
    "before", "after", "above", "below", "between", "under", "again", "further", "then", "once",
    "please", "describe", "provide", "explain", "list", "detail", "details",
})

# Domain teams register extra variants via register_synonym_variants() at app startup.
_EXTRA_SYNONYM_VARIANTS: dict[str, tuple[str, ...]] = {}
_DOMAIN_TEMPLATE_TRIGGERS: frozenset[str] = frozenset()
_DOMAIN_TEMPLATE_FN: Callable[[str], list[str]] | None = None
_DOMAIN_TEMPLATE_MODES = frozenset({
    "full",
    "domain",
    "domain_templates",
})


def register_synonym_variants(mapping: dict[str, tuple[str, ...]]) -> None:
    """Register domain-specific synonym expansions (e.g. apps.examples.proposals)."""
    _EXTRA_SYNONYM_VARIANTS.update(mapping)


def register_domain_templates(
    triggers: frozenset[str],
    template_fn: Callable[[str], list[str]],
) -> None:
    """Register domain-specific query template variants from a product app."""
    global _DOMAIN_TEMPLATE_TRIGGERS, _DOMAIN_TEMPLATE_FN
    _DOMAIN_TEMPLATE_TRIGGERS = triggers
    _DOMAIN_TEMPLATE_FN = template_fn


@dataclass(frozen=True)
class QueryExpansionResult:
    original: str
    rerank_query: str
    search_variants: list[str]


def _normalize_whitespace(text: str) -> str:
    return " ".join(text.split()).strip()


def _word_count(text: str) -> int:
    return len(_normalize_whitespace(text).split())


def _dedupe_variants(variants: list[str], max_count: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for variant in variants:
        key = variant.casefold()
        if not variant or key in seen:
            continue
        seen.add(key)
        out.append(variant)
        if len(out) >= max_count:
            break
    return out


def _synonym_variants(query_lower: str) -> list[str]:
    found: list[str] = []
    for trigger, phrases in _EXTRA_SYNONYM_VARIANTS.items():
        if trigger in query_lower:
            found.extend(phrases)
    return found


def _content_tokens(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if t not in _STOPWORDS and len(t) > 1]


def _truncate_chars(text: str, max_chars: int) -> str:
    normalized = _normalize_whitespace(text)
    if len(normalized) <= max_chars:
        return normalized
    cut = normalized[:max_chars].rsplit(" ", 1)[0]
    return cut.strip() or normalized[:max_chars].strip()


def _focus_phrases(query: str, max_phrases: int = 4, max_chars: int = 128) -> list[str]:
    normalized = _normalize_whitespace(query)
    phrases: list[str] = []
    sentences = re.split(r"[.!?;\n]+", normalized)
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        phrases.append(_truncate_chars(sentence, max_chars))
    tokens = _content_tokens(normalized)
    if len(tokens) >= 3:
        window = min(8, len(tokens))
        phrases.append(_truncate_chars(" ".join(tokens[:window]), max_chars))
        if len(tokens) > window:
            phrases.append(_truncate_chars(" ".join(tokens[-window:]), max_chars))
    mid = len(tokens) // 2
    if len(tokens) >= 6:
        phrases.append(_truncate_chars(" ".join(tokens[mid - 2 : mid + 4]), max_chars))
    return _dedupe_variants([p for p in phrases if p], max_phrases)


def expand_query(query: str) -> QueryExpansionResult:
    """Expand a user query into local search variants and a rerank-focused string."""
    original = _normalize_whitespace(query)
    if not original:
        return QueryExpansionResult(original="", rerank_query="", search_variants=[])

    from local_rag.runtime_config.access import active_rag_config

    retrieval = active_rag_config().retrieval
    max_variants = retrieval.query_variant_max
    long_threshold = retrieval.query_long_word_threshold
    query_lower = original.lower()
    variants: list[str] = [original]

    mode = retrieval.query_variant_mode.strip().lower()
    if _word_count(original) < long_threshold:
        variants.extend(_synonym_variants(query_lower))
    else:
        variants.extend(_focus_phrases(original, max_phrases=4))
        variants.extend(_synonym_variants(query_lower))
    if _should_add_domain_templates(query_lower, mode) and _DOMAIN_TEMPLATE_FN is not None:
        variants.extend(_DOMAIN_TEMPLATE_FN(original))

    search_variants = _dedupe_variants(variants, max_variants)
    if not search_variants:
        search_variants = [original]

    if _word_count(original) >= long_threshold:
        rerank_query = _select_rerank_query(original, max_chars=512)
    else:
        rerank_query = original

    return QueryExpansionResult(
        original=original,
        rerank_query=rerank_query,
        search_variants=search_variants,
    )


def legacy_full_variants(query: str) -> list[str]:
    """Legacy alias: original query plus domain templates (QUERY_VARIANT_MODE=full)."""
    templates = _DOMAIN_TEMPLATE_FN(query) if _DOMAIN_TEMPLATE_FN is not None else []
    return [query, *templates]


def _should_add_domain_templates(query_lower: str, mode: str) -> bool:
    if _DOMAIN_TEMPLATE_FN is None:
        return False
    if mode in _DOMAIN_TEMPLATE_MODES:
        return True
    return any(trigger in query_lower for trigger in _DOMAIN_TEMPLATE_TRIGGERS)


def _select_rerank_query(original: str, *, max_chars: int = 512) -> str:
    """Prefer the question sentence (containing '?') or final sentence for long queries."""
    normalized = _normalize_whitespace(original)
    raw_sentences = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", normalized) if s.strip()]
    question_sentences = [s for s in raw_sentences if "?" in s]
    if question_sentences:
        primary = question_sentences[-1]
    elif len(raw_sentences) > 1:
        primary = raw_sentences[-1]
    else:
        focus = _focus_phrases(normalized, max_phrases=1, max_chars=min(256, max_chars))
        primary = focus[0] if focus and len(focus[0]) < len(normalized) else _truncate_chars(normalized, min(256, max_chars))
    if len(primary) >= max_chars:
        if "?" in primary:
            tail = primary[-max_chars:].lstrip()
            parts = tail.split(" ", 1)
            return parts[1].strip() if len(parts) > 1 and len(parts[1].strip()) >= max_chars // 2 else tail
        return _truncate_chars(primary, max_chars)
    if len(primary) < len(normalized):
        return primary
    return _truncate_chars(primary, max(64, min(max_chars, len(normalized) - 1)))
