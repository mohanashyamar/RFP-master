/** User-facing copy for kernel retrieval status values (product UI). */

const STATUS_COPY = {
  ok: null,
  no_match: {
    tone: 'neutral',
    title: 'No matching passages',
    body: 'Try rephrasing your question or relax metadata filters. Check that documents are indexed for this library or scope.',
  },
  empty_kb: {
    tone: 'neutral',
    title: 'Knowledge base is empty',
    body: 'Upload documents and run ingest before searching or generating answers.',
  },
  kb_not_ready: {
    tone: 'warning',
    title: 'Knowledge base not ready',
    body: 'Start the library or organization from Libraries, or wait for indexing to finish, then try again.',
  },
  retrieval_error: {
    tone: 'error',
    title: 'Search could not complete',
    body: 'The retrieval step failed. Check API logs and that models are loaded, then try again.',
  },
  empty_scope: {
    tone: 'neutral',
    title: 'Nothing to search in this scope',
    body: 'This structure node has no collections underneath. Add a library collection or pick a different scope.',
  },
  scope_not_found: {
    tone: 'error',
    title: 'Scope not found',
    body: 'The selected structure node no longer exists. Refresh the page and pick a valid scope.',
  },
  generation_error: {
    tone: 'error',
    title: 'Answer generation failed',
    body: 'Search found relevant passages but the language model could not produce an answer. Check LLM settings and API logs, then try again.',
  },
}

const TONE_CLASSES = {
  neutral: 'text-slate-700 bg-slate-50 border-slate-200',
  warning: 'text-amber-900 bg-amber-50 border-amber-200',
  error: 'text-red-800 bg-red-50 border-red-200',
  info: 'text-sky-900 bg-sky-50 border-sky-200',
}

export const getRetrievalStatusPresentation = (status, message) => {
  const key = String(status || '').trim()
  const base = STATUS_COPY[key]
  if (!base && key !== 'ok') {
    return {
      tone: 'warning',
      title: 'Search notice',
      body: message || `Status: ${key || 'unknown'}`,
      className: TONE_CLASSES.warning,
    }
  }
  if (!base) return null
  return {
    ...base,
    body: message?.trim() ? message.trim() : base.body,
    className: TONE_CLASSES[base.tone] || TONE_CLASSES.neutral,
  }
}

export const getBm25StalePresentation = () => ({
  tone: 'info',
  title: 'Keyword index (BM25) not loaded',
  body: 'Search is using vector similarity only. Re-run ingest or restart the API after indexing so hybrid ranking can load the BM25 sidecar.',
  className: TONE_CLASSES.info,
})

/** Parse ingest job log lines written by the API (`bm25_ready=false`). */
export const ingestBm25WarningFromJob = (job) => {
  if (!job || job.running) return false
  const lines = job.logs || []
  return lines.some((line) => /bm25_ready\s*=\s*false/i.test(String(line)))
}

export const libraryLabelForProject = (projectId, libraries) => {
  if (!projectId) return ''
  const match = (libraries || []).find((n) => n.project_id === projectId)
  return match?.display_name || projectId
}
