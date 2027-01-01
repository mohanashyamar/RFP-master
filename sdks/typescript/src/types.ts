export interface RetrievalFilters {
  filter_source?: string;
  filter_doc_type?: string;
  filter_team?: string;
  filter_doc_year?: string;
  filter_corpus_type?: string;
  filter_business_unit?: string;
  filter_sheet_name?: string;
  filter_chunk_kind?: string;
  filter_group_label?: string;
  filter_absent_in?: string;
  filter_period?: string;
  filter_corpus_tags?: Record<string, string>;
}

export interface SearchRequest extends RetrievalFilters {
  query: string;
  max_results?: number;
  query_variants?: string[];
}

export interface GenerateRequest extends RetrievalFilters {
  question: string;
  max_results?: number;
  query_variants?: string[];
  agentic?: boolean;
  agentic_max_steps?: number;
}

export interface ChunkResult {
  document: string;
  source: string;
  doc_type: string;
  page: unknown;
  score?: number;
  vector_score?: number;
  rerank_score?: number;
  chunk_id?: string;
  project_id?: string | null;
  bboxes?: Record<string, unknown>[];
  section_heading?: string;
}

export interface SearchResult {
  query: string;
  status: string;
  message?: string;
  total_found: number;
  results: ChunkResult[];
  metadata?: Record<string, unknown>;
  org_id?: string;
  project_ids?: string[];
}

export interface Citation {
  source: string;
  document?: string;
  page?: unknown;
  chunk_id?: string;
  section_heading?: string;
  score?: number;
}

export interface Answer {
  question: string;
  answer: string;
  sources: string[];
  results: ChunkResult[];
  status: string;
  message?: string;
  metadata?: Record<string, unknown>;
  faithfulness?: Record<string, unknown>;
  citations: Citation[];
}

export interface StreamEvent {
  type: string;
  text?: string;
  error?: string;
  answer?: string;
  sources?: string[];
  results?: ChunkResult[];
  [key: string]: unknown;
}

export interface HealthLive {
  status: string;
}

export interface HealthReady {
  status: string;
  ready: boolean;
  [key: string]: unknown;
}

export interface HealthStatus {
  status: string;
  db_ready: boolean;
  chunk_count: number;
  embedding_model: string;
  [key: string]: unknown;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  must_change_password?: boolean;
  mfa_enrollment_required?: boolean;
}

export interface ProjectSummary {
  project_id: string;
  display_name?: string | null;
  embedding_model?: string | null;
  status?: string | null;
  has_index?: boolean;
  indexed_chunks?: number | null;
}

export interface ProjectList {
  projects: ProjectSummary[];
  active_project_id?: string | null;
  running_project_ids?: string[];
  org_id?: string | null;
}

export interface IngestUploadResult {
  status: string;
  files: string[];
  rejected: string[];
  project_id?: string;
}

export interface IngestStartResult {
  status: string;
  project_id?: string;
  file_count?: number;
  inprocess?: boolean;
  job_id?: string | null;
}

export interface IngestJob {
  running: boolean;
  status: string;
  logs?: unknown[];
  progress?: unknown;
  job_id?: string | null;
  last_error?: string | null;
}

export interface ApiKeyCreated {
  status: string;
  id: number;
  key_secret: string;
  role?: string;
}

export interface StartIngestOptions {
  formats?: string[];
  clean_first?: boolean;
  sweep_removed_sources?: boolean;
  run_after_utc?: string;
  webhook_url?: string;
  priority?: "standard" | "high";
  idempotencyKey?: string;
}

export interface NexusClientOptions {
  baseUrl?: string;
  apiKey?: string;
  accessToken?: string;
  orgId?: string;
  timeoutMs?: number;
  maxRetries?: number;
  fetch?: typeof fetch;
}

export function citationsFromAnswer(answer: Omit<Answer, "citations">): Citation[] {
  if (answer.results?.length) {
    return answer.results.map((hit) => ({
      source: hit.source,
      document: hit.document,
      page: hit.page,
      chunk_id: hit.chunk_id,
      section_heading: hit.section_heading,
      score: hit.rerank_score ?? hit.score,
    }));
  }
  return (answer.sources ?? []).map((source) => ({ source }));
}

export function isTerminalJob(job: IngestJob): boolean {
  if (job.running) return false;
  return !["queued", "starting", "running"].includes(job.status);
}
