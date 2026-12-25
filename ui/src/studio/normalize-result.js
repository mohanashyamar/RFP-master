/** Normalize slim test-search rows to a consistent result shape for UI. */

export const normalizeSearchResult = (row) => ({
  document: row.document ?? '',
  source: row.source ?? '—',
  rerank_score: row.rerank_score ?? row.score ?? 0,
  doc_type: row.doc_type ?? '—',
  page: row.page ?? null,
  chunk_id: row.chunk_id ?? null,
  project_id: row.project_id ?? null,
  bboxes: Array.isArray(row.bboxes) ? row.bboxes : [],
  section_heading: row.section_heading ?? '',
})
