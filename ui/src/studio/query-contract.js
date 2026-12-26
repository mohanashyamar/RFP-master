/**
 * UI ↔ API payload builders aligned with FastAPI schemas (OrgQueryRequest, SearchRequest, etc.).
 */

export const EMPTY_SEARCH_FILTERS = {
  filter_source: '',
  filter_doc_type: '',
  filter_team: '',
  filter_doc_year: '',
  filter_corpus_type: '',
  filter_business_unit: '',
  filter_sheet_name: '',
  filter_chunk_kind: '',
  filter_group_label: '',
  filter_absent_in: '',
  filter_period: '',
  filter_corpus_tags: null,
}

export const TABULAR_SEARCH_FILTER_FIELDS = [
  { key: 'filter_sheet_name', label: 'Sheet name' },
  { key: 'filter_chunk_kind', label: 'Chunk kind' },
  { key: 'filter_group_label', label: 'Group label' },
  { key: 'filter_absent_in', label: 'Absent in column' },
  { key: 'filter_period', label: 'Period' },
]

export const emptySearchFilters = () => ({ ...EMPTY_SEARCH_FILTERS })

export const isTabularSearchContext = (filters = {}) => {
  const corpus = String(filters.filter_corpus_type || '').trim().toLowerCase()
  if (['xlsx', 'tabular', 'excel', 'spreadsheet'].includes(corpus)) {
    return true
  }
  return TABULAR_SEARCH_FILTER_FIELDS.some(({ key }) => String(filters[key] || '').trim())
}

export const buildFilterPayload = (filters = {}) => {
  const payload = {}
  Object.entries(filters).forEach(([key, value]) => {
    if (value == null) return
    if (typeof value === 'object' && !Array.isArray(value)) {
      const cleaned = {}
      Object.entries(value).forEach(([tagKey, tagVal]) => {
        const k = String(tagKey || '').trim()
        const v = String(tagVal ?? '').trim()
        if (k && v) cleaned[k] = v
      })
      if (Object.keys(cleaned).length > 0) payload[key] = cleaned
      return
    }
    const text = String(value || '').trim()
    if (text) payload[key] = text
  })
  return payload
}

export const buildOrgRequestHeaders = (orgId) => {
  const id = String(orgId || '').trim()
  if (!id) {
    throw new Error('Organization context is required')
  }
  return { 'X-Org-Id': id }
}

const QUERY_MAX_CHARS = 4000

const requireQueryText = (query, emptyMessage) => {
  const text = String(query || '').trim()
  if (!text) {
    throw new Error(emptyMessage)
  }
  if (text.length > QUERY_MAX_CHARS) {
    throw new Error(`Query must be ${QUERY_MAX_CHARS} characters or fewer`)
  }
  return text
}

export const buildSearchBody = ({ query, maxResults = 8, filters = {} }) => {
  const text = requireQueryText(query, 'Query text is required')
  return {
    query: text,
    max_results: maxResults,
    ...buildFilterPayload(filters),
  }
}

/** OrgQueryRequest — `query` is required; `question` set when streaming generate. */
export const buildOrgQueryBody = ({
  query,
  scopeNodeId,
  maxResults = 8,
  generate = false,
  filters = {},
  agentic = false,
  agenticMaxSteps,
}) => {
  const text = requireQueryText(query, 'Query text is required')
  const body = {
    query: text,
    max_results: maxResults,
    generate,
    ...buildFilterPayload(filters),
  }
  if (scopeNodeId) {
    body.scope_node_id = scopeNodeId
  }
  if (generate) {
    body.question = text
  }
  if (agentic) {
    body.agentic = true
    if (agenticMaxSteps != null) body.agentic_max_steps = agenticMaxSteps
  }
  return body
}

/** GenerateRequest — project-scoped generate uses `question`. */
export const buildProjectGenerateBody = ({
  query,
  maxResults = 8,
  filters = {},
  agentic = false,
  agenticMaxSteps,
}) => {
  const text = requireQueryText(query, 'Question text is required')
  const body = {
    question: text,
    max_results: maxResults,
    ...buildFilterPayload(filters),
  }
  if (agentic) {
    body.agentic = true
    if (agenticMaxSteps != null) body.agentic_max_steps = agenticMaxSteps
  }
  return body
}

const normalizeSourceString = (value) => {
  if (value == null) return ''
  if (typeof value === 'string') return value.trim()
  if (typeof value === 'object' && value.source) return String(value.source).trim()
  if (typeof value === 'object' && value.document) return String(value.document).trim()
  return String(value).trim()
}

/** FeedbackRequest — sources must be list[str]. */
export const normalizeFeedbackPayload = ({
  rating,
  query,
  answer,
  projectId,
  orgId,
  sources = [],
  correction,
  resultIds,
}) => {
  const trimmedQuery = String(query || '').trim()
  if (!trimmedQuery) {
    throw new Error('Feedback query is required')
  }
  return {
    rating,
    query: trimmedQuery,
    answer: answer || undefined,
    project_id: projectId || undefined,
    org_id: orgId || undefined,
    sources: sources.map(normalizeSourceString).filter(Boolean),
    correction: correction || undefined,
    result_ids: resultIds || [],
  }
}
