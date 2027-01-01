"""Pydantic models for the Nexus RAG HTTP API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class APIModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class RetrievalFilters(APIModel):
    filter_source: str | None = None
    filter_doc_type: str | None = None
    filter_team: str | None = None
    filter_doc_year: str | None = None
    filter_corpus_type: str | None = None
    filter_business_unit: str | None = None
    filter_sheet_name: str | None = None
    filter_chunk_kind: str | None = None
    filter_group_label: str | None = None
    filter_absent_in: str | None = None
    filter_period: str | None = None
    filter_corpus_tags: dict[str, str] | None = None

    def to_payload(self) -> dict[str, Any]:
        return self.model_dump(exclude_none=True)


class SearchRequest(RetrievalFilters):
    query: str
    max_results: int = 5
    query_variants: list[str] = Field(default_factory=list)


class GenerateRequest(RetrievalFilters):
    question: str
    max_results: int = 5
    query_variants: list[str] = Field(default_factory=list)
    agentic: bool = False
    agentic_max_steps: int = 3


class OrgQueryRequest(RetrievalFilters):
    query: str
    question: str | None = None
    generate: bool = False
    scope_node_id: str | None = None
    max_results: int = 5
    query_variants: list[str] = Field(default_factory=list)
    agentic: bool = False
    agentic_max_steps: int = 3


class ChunkResult(APIModel):
    document: str = ""
    source: str = ""
    doc_type: str = ""
    page: Any = None
    score: float | None = None
    vector_score: float | None = None
    rerank_score: float | None = None
    chunk_id: str = ""
    project_id: str | None = None
    bboxes: list[dict[str, Any]] = Field(default_factory=list)
    section_heading: str = ""


class SearchResult(APIModel):
    query: str = ""
    status: str = ""
    message: str = ""
    total_found: int = 0
    results: list[ChunkResult] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    org_id: str | None = None
    project_ids: list[str] | None = None
    scope_node_id: str | None = None


class Citation(APIModel):
    source: str
    document: str = ""
    page: Any = None
    chunk_id: str = ""
    section_heading: str = ""
    score: float | None = None


class Answer(APIModel):
    question: str = ""
    answer: str = ""
    sources: list[str] = Field(default_factory=list)
    results: list[ChunkResult] = Field(default_factory=list)
    status: str = ""
    message: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)
    faithfulness: dict[str, Any] | None = None
    org_id: str | None = None
    generation_ms: float | None = None

    @property
    def citations(self) -> list[Citation]:
        citations: list[Citation] = []
        for hit in self.results:
            citations.append(
                Citation(
                    source=hit.source,
                    document=hit.document,
                    page=hit.page,
                    chunk_id=hit.chunk_id,
                    section_heading=hit.section_heading,
                    score=hit.rerank_score if hit.rerank_score is not None else hit.score,
                )
            )
        if citations:
            return citations
        return [Citation(source=name) for name in self.sources]


class StreamEvent(APIModel):
    type: str
    text: str | None = None
    error: str | None = None


class HealthLive(APIModel):
    status: str


class HealthReady(APIModel):
    status: str
    ready: bool = False
    db_ready: bool | None = None
    kernel_started: bool | None = None
    components: dict[str, str] | None = None


class HealthStatus(APIModel):
    status: str
    db_ready: bool = False
    chunk_count: int = 0
    embedding_model: str = ""
    llm_ready: bool | None = None
    reranker_ready: bool | None = None
    kernel_started: bool | None = None
    models: dict[str, bool] | None = None


class KnowledgeBaseStatus(APIModel):
    ready: bool = False
    chunk_count: int = 0
    document_count: int = 0
    embedding_model: str = ""
    message: str = ""
    kernel_started: bool = False
    kernel_status: str = ""


class TokenPair(APIModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 0
    must_change_password: bool = False
    mfa_enrollment_required: bool = False


class ProjectSummary(APIModel):
    project_id: str
    display_name: str | None = None
    embedding_model: str | None = None
    reranker_model: str | None = None
    chunk_tokens: int | None = None
    overlap_tokens: int | None = None
    status: str | None = None
    has_index: bool | None = None
    indexed_chunks: int | None = None


class ProjectList(APIModel):
    projects: list[ProjectSummary] = Field(default_factory=list)
    active_project_id: str | None = None
    running_project_ids: list[str] = Field(default_factory=list)
    org_id: str | None = None


class IngestUploadResult(APIModel):
    status: str = ""
    files: list[str] = Field(default_factory=list)
    rejected: list[str] = Field(default_factory=list)
    project_id: str | None = None


class IngestStartResult(APIModel):
    status: str = ""
    project_id: str | None = None
    file_count: int | None = None
    inprocess: bool | None = None
    job_id: str | None = None
    sweep_removed_sources: bool | None = None


class IngestJob(APIModel):
    running: bool = False
    status: str = "idle"
    logs: list[Any] = Field(default_factory=list)
    progress: Any = None
    started_at: Any = None
    finished_at: Any = None
    job_id: str | None = None
    last_error: str | None = None

    @property
    def is_terminal(self) -> bool:
        if self.running:
            return False
        return self.status not in {"queued", "starting", "running"}


class IngestFile(APIModel):
    name: str = ""
    ext: str | None = None
    size_kb: float | None = None
    doc_hash: str | None = None
    chunk_count: int | None = None
    status: str | None = None


class ApiKeyCreated(APIModel):
    status: str = ""
    id: int
    key_secret: str
    role: str | None = None


class StartIngestRequest(APIModel):
    formats: list[str] | None = None
    clean_first: bool = False
    sweep_removed_sources: bool = True
    run_after_utc: str | None = None
    webhook_url: str | None = None
    priority: str | None = "standard"
