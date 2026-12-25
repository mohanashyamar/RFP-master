/** Keys bound in Settings — only these are written on Save (mirrors config_registry SETTINGS_SAVE_KEYS). */
export const SETTINGS_SAVE_KEYS = [
  'RETRIEVAL_PRESET',
  'EMBEDDING_MODEL', 'RERANKER_MODEL',
  'EMBEDDING_QUERY_FAMILY',
  'EMBEDDING_INFERENCE_PROVIDER', 'RERANKER_INFERENCE_PROVIDER',
  'LLM_PROVIDER', 'LLM_MODEL', 'LLM_API_KEY', 'LLM_BASE_URL', 'LLM_MAX_OUTPUT_TOKENS',
  'INGEST_CHUNK_SIZE_TOKENS', 'INGEST_CHUNK_OVERLAP_TOKENS', 'INGEST_MIN_CHUNK_CHARS',
  'INGEST_CORPUS_TAGS', 'INGEST_ENRICH_METADATA', 'INGEST_PDF_TABLE_MODE', 'INGEST_EXCEL_MARKDOWN_MODE',
  'INGEST_EXCEL_FLATTEN_MERGES', 'INGEST_TABULAR_MIN_CHUNK_CHARS', 'INGEST_TABULAR_PIVOT_THRESHOLD',
  'INGEST_TABULAR_MATRIX_THRESHOLD', 'INGEST_TABULAR_TRANSPOSED_THRESHOLD',
  'INGEST_TABULAR_MIN_SHAPE_CONFIDENCE', 'INGEST_TABULAR_GROUP_SUMMARY_MAX_ROWS',
  'VECTOR_FETCH_PER_QUERY', 'RERANK_POOL_MULTIPLIER',
  'RRF_K', 'RRF_WEIGHT_DENSE', 'RRF_WEIGHT_SPARSE', 'QUERY_VARIANT_MODE',
  'RESCUE_MODE', 'RETRIEVAL_CONFIDENCE_THRESHOLD',
  'RETRIEVAL_RESCUE_TOPN_MULTIPLIER', 'RETRIEVAL_RESCUE_VARIANT_MODE',
  'NO_MATCH_FORENSICS_MODE', 'RETRIEVAL_LOG_NO_MATCH_TOP_K',
  'RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS',
  'RERANK_INSTRUCTION',
  'COLLECTION_NAME',
]

function envValuesEqual(left, right) {
  return String(left ?? '').trim() === String(right ?? '').trim()
}

export function buildSavePayload(cfg) {
  const updates = {}
  for (const k of SETTINGS_SAVE_KEYS) {
    if (cfg[k] !== undefined && cfg[k] !== null) {
      updates[k] = String(cfg[k])
    }
  }
  return updates
}

/** Send only keys whose values differ from the last loaded snapshot. */
export function buildSavePayloadDirty(cfg, baselineCfg) {
  const updates = {}
  for (const k of SETTINGS_SAVE_KEYS) {
    if (cfg[k] === undefined || cfg[k] === null) continue
    const next = String(cfg[k])
    const prev = baselineCfg?.[k]
    if (!envValuesEqual(next, prev)) {
      updates[k] = next
    }
  }
  return updates
}
