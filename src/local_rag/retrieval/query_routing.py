"""Heuristic query routing to dense/sparse RRF weight presets."""

from __future__ import annotations

import re
from typing import Literal

from local_rag.core.rag_config import RetrievalConfig

QueryRoute = Literal["factual", "list", "comparison", "general"]

_LIST_PREFIX = re.compile(
    r"^(list|enumerate|name\s+all|what\s+are\s+(the|all)|show\s+all|give\s+me\s+all)\b",
    re.I,
)
_COMPARISON = re.compile(
    r"\b(vs\.?|versus|compare|comparison|difference\s+between|better\s+than|worse\s+than)\b",
    re.I,
)
_FACTUAL = re.compile(
    r"^(who|what|when|where|how\s+many|how\s+much|is\s+there|does\s+)\b",
    re.I,
)


def classify_query_route(query: str) -> QueryRoute:
    text = (query or "").strip()
    if not text:
        return "general"
    if _LIST_PREFIX.search(text):
        return "list"
    if _COMPARISON.search(text):
        return "comparison"
    if _FACTUAL.search(text):
        return "factual"
    return "general"


def route_rrf_weights(route: QueryRoute, cfg: RetrievalConfig) -> tuple[float, float]:
    """Return ``(dense_weight, sparse_weight)`` for the classified route."""
    if route == "list":
        return (max(0.1, cfg.rrf_weight_dense * 0.65), cfg.rrf_weight_sparse * 1.35)
    if route == "comparison":
        return (cfg.rrf_weight_dense * 1.15, cfg.rrf_weight_sparse * 1.15)
    if route == "factual":
        return (cfg.rrf_weight_dense * 1.35, max(0.1, cfg.rrf_weight_sparse * 0.75))
    return (cfg.rrf_weight_dense, cfg.rrf_weight_sparse)


def resolve_route_weights(
    query: str,
    cfg: RetrievalConfig,
) -> tuple[QueryRoute, float, float]:
    """Classify *query* and return route label plus dense/sparse weights."""
    route = classify_query_route(query)
    dense, sparse = route_rrf_weights(route, cfg)
    return route, dense, sparse
