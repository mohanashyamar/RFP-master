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


def _variant_cap() -> int:
    return max(1, int(active_rag_config().retrieval.query_variant_max))


def _prioritize_variants(
    original: str,
    extra: list[str] | None,
    auto_variants: list[str],
) -> list[str]:
    """Keep original first, then caller-supplied variants, then auto-generated variants."""
    ordered: list[str] = []
    if original:
        ordered.append(original)
    if extra:
        ordered.extend(extra)
    ordered.extend(auto_variants)
    deduped = dedupe_variants(ordered)
    cap = _variant_cap()
    return (deduped[:cap]) if deduped else ([original] if original else [])


def expand_minimal_query(query: str, extra: list[str] | None):
    from local_rag.query_expansion import QueryExpansionResult

    original = " ".join(query.split()).strip()
    return QueryExpansionResult(
        original=original,
        rerank_query=original,
        search_variants=_prioritize_variants(original, extra, []),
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
    auto_variants = list(base.search_variants)
    if hypo:
        auto_variants.insert(1, hypo)
    return QueryExpansionResult(
        original=base.original,
        rerank_query=base.rerank_query,
        search_variants=_prioritize_variants(base.original, extra, auto_variants),
    )


def expand_full_query(query: str, extra: list[str] | None):
    from local_rag.query_expansion import QueryExpansionResult, legacy_full_variants

    original = " ".join(query.split()).strip()
    return QueryExpansionResult(
        original=original,
        rerank_query=original,
        search_variants=_prioritize_variants(original, extra, legacy_full_variants(query)),
    )


def merge_extra_variants(expansion, extra: list[str] | None):
    from local_rag.query_expansion import QueryExpansionResult

    if not extra:
        return expansion
    return QueryExpansionResult(
        original=expansion.original,
        rerank_query=expansion.rerank_query,
        search_variants=_prioritize_variants(
            expansion.original,
            extra,
            list(expansion.search_variants),
        ),
    )
