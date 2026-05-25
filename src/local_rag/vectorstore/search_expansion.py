"""Query expansion helpers for hybrid search."""

from __future__ import annotations

from local_rag.logger import log
from local_rag.runtime_config.access import active_rag_config


def dedupe_variants(variants: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for variant in variants:
        key = variant.casefold()
        if variant and key not in seen:
            seen.add(key)
            out.append(variant)
    return out


def expand_minimal_query(query: str, extra: list[str] | None):
    from local_rag.query_expansion import QueryExpansionResult

    original = " ".join(query.split()).strip()
    variants = [original] if original else []
    if extra:
        variants.extend(extra)
    deduped = dedupe_variants(variants)
    return QueryExpansionResult(
        original=original,
        rerank_query=original,
        search_variants=deduped or [original],
    )


def expand_hyde_query(query: str, extra: list[str] | None, smart_expander):
    from local_rag.query_expansion import QueryExpansionResult, expand_query

    try:
        from local_rag.llm import generate_hyde_passage

        hypo = generate_hyde_passage(query).strip()
    except Exception as exc:
        log.warning("[vectorstore] HyDE expansion failed, using smart: %s", exc)
        return smart_expander(query, extra, "smart")
    base = expand_query(query)
    variants = list(base.search_variants)
    if hypo:
        variants.insert(1, hypo)
    if extra:
        variants.extend(extra)
    return QueryExpansionResult(
        original=base.original,
        rerank_query=base.rerank_query,
        search_variants=dedupe_variants(variants)[
            : active_rag_config().retrieval.query_variant_max
        ],
    )


def expand_full_query(query: str, extra: list[str] | None):
    from local_rag.query_expansion import QueryExpansionResult, legacy_full_variants

    variants = legacy_full_variants(query)
    if extra:
        variants.extend(extra)
    original = " ".join(query.split()).strip()
    deduped = dedupe_variants(variants)
    return QueryExpansionResult(
        original=original,
        rerank_query=original,
        search_variants=deduped or [original],
    )


def merge_extra_variants(expansion, extra: list[str] | None):
    from local_rag.query_expansion import QueryExpansionResult

    if not extra:
        return expansion
    merged = list(expansion.search_variants) + list(extra)
    return QueryExpansionResult(
        original=expansion.original,
        rerank_query=expansion.rerank_query,
        search_variants=dedupe_variants(merged)[
            : active_rag_config().retrieval.query_variant_max
        ],
    )
