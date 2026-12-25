"""Agentic multi-hop retrieval and self-correction engine."""

from local_rag.retrieval.agentic.loop import (
    DEFAULT_COVERAGE_THRESHOLD,
    DEFAULT_MAX_STEPS,
    DEFAULT_MAX_SUB_QUERIES,
    MAX_ALLOWED_STEPS,
    compute_evidence_coverage,
    merge_and_dedupe_passages,
    run_agentic_retrieval,
)
from local_rag.retrieval.agentic.planner import (
    extract_gap_followup_query,
    extract_key_terms,
    plan_agentic_queries,
)
from local_rag.retrieval.agentic.schemas import (
    AgenticRetrievalResult,
    AgenticStep,
    AgenticStepSchema,
    AgenticTrace,
    AgenticTraceSchema,
    PlannedSubQuery,
)
from local_rag.retrieval.agentic.tools import AgenticToolRegistry

__all__ = [
    "AgenticRetrievalResult",
    "AgenticStep",
    "AgenticStepSchema",
    "AgenticToolRegistry",
    "AgenticTrace",
    "AgenticTraceSchema",
    "DEFAULT_COVERAGE_THRESHOLD",
    "DEFAULT_MAX_STEPS",
    "DEFAULT_MAX_SUB_QUERIES",
    "MAX_ALLOWED_STEPS",
    "PlannedSubQuery",
    "compute_evidence_coverage",
    "extract_gap_followup_query",
    "extract_key_terms",
    "merge_and_dedupe_passages",
    "plan_agentic_queries",
    "run_agentic_retrieval",
]
