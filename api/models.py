"""
api/models.py
-------------
Pydantic request and response schemas for the SmartD API.

Designed with future extensibility in mind:
  - LLM provider fields exist but are optional (future use)
  - All responses include metadata fields for tracing and debugging
  - Versioned via API path prefix (/api/v1/) for breaking-change safety
"""

from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field, field_validator


# ── Request schemas ────────────────────────────────────────────────────────────

class SearchRequest(BaseModel):
    """POST /api/search — search the vector database."""

    query: str = Field(
        ...,
        min_length=1,
        max_length=4000,
        description="The question or topic to search for in the knowledge base.",
        examples=["data security policy and encryption standards"],
    )
    max_results: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Number of re-ranked results to return.",
    )
    # Optional: caller-supplied query phrasings for multi-query expansion.
    # Variant generation (when needed) happens in the retrieval pipeline, not here.
    query_variants: list[str] = Field(
        default_factory=list,
        max_length=10,
        description="Optional additional query phrasings for higher recall (max 10).",
    )

    @field_validator("query")
    @classmethod
    def _reject_blank_query(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("query must not be blank")
        return value

    @field_validator("query_variants")
    @classmethod
    def _validate_query_variants(cls, variants: list[str]) -> list[str]:
        if len(variants) > 10:
            raise ValueError("query_variants must contain at most 10 items")
        cleaned: list[str] = []
        for item in variants:
            text = str(item or "").strip()
            if len(text) > 1000:
                raise ValueError("each query_variant must be at most 1000 characters")
            if text:
                cleaned.append(text)
        return cleaned
    filter_source: str | None = Field(
        default=None,
        description="Restrict results to a specific source filename, e.g. 'policy_2024.pdf'.",
    )
    filter_doc_type: str | None = Field(
        default=None,
        description="Restrict results to a document type, e.g. 'pdf', 'xlsx', 'docx'.",
    )
    filter_team: str | None = Field(
        default=None,
        description="Restrict results to chunks tagged at ingest with team=… (INGEST_CORPUS_TAGS).",
    )
    filter_doc_year: str | None = Field(
        default=None,
        description="Restrict results to chunks tagged with doc_year=… at ingest.",
    )
    filter_corpus_type: str | None = Field(
        default=None,
        description="Restrict results to chunks tagged with corpus_type=… at ingest.",
    )
    filter_business_unit: str | None = Field(
        default=None,
        description="Restrict results to chunks tagged with business_unit=… at ingest.",
    )
    filter_sheet_name: str | None = Field(
        default=None,
        description="Restrict results to a spreadsheet sheet name (tabular ingest).",
    )
    filter_chunk_kind: str | None = Field(
        default=None,
        description="Restrict results to a tabular chunk kind: summary, row, column_slice, group_summary, zone_prose.",
    )
    filter_group_label: str | None = Field(
        default=None,
        description="Restrict results to rows tagged with a tabular group label (e.g. APAC).",
    )
    filter_absent_in: str | None = Field(
        default=None,
        description="Restrict results to matrix rows where a vendor/column is absent (substring match).",
    )
    filter_period: str | None = Field(
        default=None,
        description="Restrict results to column_slice chunks for a specific period/column header.",
    )
    filter_corpus_tags: dict[str, str] | None = Field(
        default=None,
        description="Additional corpus tag key-value filters applied at retrieval.",
    )


def _provider_base_url_examples() -> list[str]:
    examples = [
        "http://localhost:11434/v1",
        "https://api.openai.com/v1",
    ]
    try:
        from local_rag.runtime.public_urls import resolve_api_public_url

        examples.append(f"{resolve_api_public_url().rstrip('/')}/v1")
    except Exception:
        examples.append("http://localhost:8000/v1")
    return examples


class ProviderModelsRequest(BaseModel):
    """POST /api/providers/models — fetch available models from an LLM endpoint."""

    base_url: str = Field(
        ...,
        description="LLM provider base URL.",
        examples=_provider_base_url_examples(),
    )
    api_key: str = Field(
        default="",
        description="API key (leave empty for local providers like Ollama).",
    )


# ── Response schemas ───────────────────────────────────────────────────────────

class SearchMetadata(BaseModel):
    """Shared retrieval timing and scoring fields for search-style endpoints."""

    total_found: int = 0
    total_results: int = 0
    rerank_ms: float = 0.0
    used_rescue: bool = False


class ChunkResult(BaseModel):
    """A single retrieved and ranked passage from the knowledge base."""

    document     : str
    source       : str   = Field(description="Source filename")
    doc_type     : str   = Field(description="File type: PDF, DOCX, XLSX, etc.")
    page         : Any   = Field(description="Page or sheet number/name")
    vector_score : float = Field(description="Hybrid RRF fusion score or dense cosine similarity score")
    rerank_score : float = Field(
        description="Calibrated rerank score (sigmoid of cross-encoder logit minus bias); compare to RETRIEVAL_CONFIDENCE_THRESHOLD",
    )
    chunk_id     : str   = Field(default="", description="Stable chunk id from the vector index (e.g. chunk_0)")
    bboxes       : list[dict[str, Any]] = Field(default_factory=list, description="Normalized 0..1 page bounding boxes")
    section_heading: str = Field(default="", description="Section heading context for the passage")

    @classmethod
    def from_search_result(cls, result: Any) -> ChunkResult:
        raw_bboxes = getattr(result, "bboxes", None)
        bboxes = list(raw_bboxes) if isinstance(raw_bboxes, (list, tuple)) else []
        return cls(
            document=result.document,
            source=result.source,
            doc_type=result.doc_type,
            page=result.page,
            vector_score=result.vector_score,
            rerank_score=result.rerank_score,
            chunk_id=result.chunk_id,
            bboxes=bboxes,
            section_heading=str(getattr(result, "section_heading", "") or ""),
        )


class SearchResponse(BaseModel):
    """Response for POST /api/search."""

    query         : str
    status        : str = Field(description="ok | kb_not_ready | empty_kb | no_match | retrieval_error")
    message       : str = ""
    results       : list[ChunkResult]
    total_found   : int
    metadata      : dict[str, Any] = Field(default_factory=dict)
    # Low-confidence candidates (status != ok); returned for UI debug display only.
    debug_results : list[dict[str, Any]] = Field(default_factory=list)
    answer        : str | None = None
    llm_provider  : str | None = None
    llm_model     : str | None = None


class HealthResponse(BaseModel):
    """T2 operational health (authenticated)."""

    status         : str
    db_ready       : bool
    chunk_count    : int
    embedding_model: str
    version        : str = "1.0.0"
    llm_ready      : bool | None = None
    reranker_ready : bool | None = None
    models         : dict[str, bool] | None = None
    kernel_started : bool | None = Field(
        default=None,
        description="RAG kernel context started (probe_health.started).",
    )


class StatusResponse(BaseModel):
    """T2 operational status (authenticated)."""

    ready: bool
    chunk_count: int
    document_count: int
    embedding_model: str
    message: str
    kernel_started: bool
    kernel_status: str


class AdminDiagnosticsResponse(BaseModel):
    """T3 admin diagnostics."""

    ready: bool
    chunk_count: int
    source_files: list[str]
    document_count: int
    embedding_model: str
    db_path: str
    message: str
    kernel: dict[str, Any]
    kernel_started: bool
    disk: dict[str, Any]


class ProviderModelsResponse(BaseModel):
    """Response for POST /api/providers/models."""

    base_url      : str
    detected_type : str         # "ollama" | "openai" | "anthropic" | "generic"
    models        : list[str]
    reachable     : bool
    error         : str | None = None


class FeedbackRequest(BaseModel):
    """POST /api/feedback — thumbs up/down on a query or generated answer."""

    rating: int = Field(..., description="1 for helpful, -1 for not helpful")
    query: str = Field(..., min_length=1)
    project_id: str | None = None
    org_id: str | None = None
    answer: str | None = None
    result_ids: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    correction: str | None = None


class FeedbackResponse(BaseModel):
    stored: bool
    id: str | None = None

