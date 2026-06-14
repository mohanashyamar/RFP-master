"""Types for per-organization retrieval tuning."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

ORG_RETRIEVAL_TUNING_KEYS: frozenset[str] = frozenset(
    {
        "RETRIEVAL_PRESET",
        "VECTOR_FETCH_PER_QUERY",
        "RERANK_POOL_MULTIPLIER",
        "RRF_K",
        "RRF_WEIGHT_DENSE",
        "RRF_WEIGHT_SPARSE",
        "QUERY_VARIANT_MODE",
        "RESCUE_MODE",
        "RETRIEVAL_CONFIDENCE_THRESHOLD",
        "RETRIEVAL_RESCUE_TOPN_MULTIPLIER",
        "RETRIEVAL_RESCUE_VARIANT_MODE",
        "NO_MATCH_FORENSICS_MODE",
        "RETRIEVAL_LOG_NO_MATCH_TOP_K",
        "RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS",
        "RERANK_INSTRUCTION",
    }
)


@dataclass(frozen=True)
class OrgRetrievalConfigRow:
    org_id: str
    values: dict[str, str]
    updated_at: datetime | None
