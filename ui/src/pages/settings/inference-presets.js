/**
 * Settings retrieval presets — loaded from GET /api/projects/inference-presets
 * (models/search_stacks.json via API; not hardcoded model ids).
 */

import { requestJson } from '../../lib/api-client'

export const PRESET_RECOMMENDED = 'recommended'
export const PRESET_HIGHER_ACCURACY = 'higher_accuracy'

const SHARED_TUNING = {
  VECTOR_FETCH_PER_QUERY: '10',
  RERANK_POOL_MULTIPLIER: '4',
  QUERY_VARIANT_MODE: 'smart',
  RETRIEVAL_ENABLE_RESCUE: 'false',
  RETRIEVAL_CONFIDENCE_THRESHOLD: '0.45',
}

let cachedPresets = null

export async function loadInferencePresets() {
  if (cachedPresets) {
    return cachedPresets
  }
  const data = await requestJson('/api/projects/inference-presets')
  const byId = {}
  for (const row of data.presets || []) {
    byId[row.preset_id] = row
  }
  cachedPresets = byId
  return byId
}

export function applyPresetToCfg(prev, presetRow) {
  return {
    ...prev,
    ...SHARED_TUNING,
    RETRIEVAL_PRESET: presetRow.preset_id,
    EMBEDDING_MODEL: presetRow.embedding_model,
    RERANKER_MODEL: presetRow.reranker_model,
    EMBEDDING_QUERY_FAMILY: presetRow.embedding_query_family,
    INGEST_CHUNK_SIZE_TOKENS: String(presetRow.chunk_tokens),
    INGEST_CHUNK_OVERLAP_TOKENS: String(presetRow.overlap_tokens),
  }
}

export async function applyRecommendedPreset(prev) {
  const presets = await loadInferencePresets()
  const row = presets[PRESET_RECOMMENDED]
  if (!row) {
    throw new Error('Recommended preset missing from API')
  }
  return applyPresetToCfg(prev, row)
}

export async function applyHigherAccuracyPreset(prev) {
  const presets = await loadInferencePresets()
  const row = presets[PRESET_HIGHER_ACCURACY]
  if (!row) {
    throw new Error('Higher-accuracy preset missing from API')
  }
  return applyPresetToCfg(prev, row)
}

export function inferPresetLabel(cfg, presetsById) {
  const preset = (cfg.RETRIEVAL_PRESET || '').toLowerCase()
  if (presetsById?.[preset]?.label) {
    return presetsById[preset].label
  }
  if (preset === PRESET_HIGHER_ACCURACY) return 'Higher-accuracy'
  if (preset === PRESET_RECOMMENDED) return 'Recommended'
  return 'Custom'
}

export function activeStackSummary(cfg) {
  const variant = (cfg.QUERY_VARIANT_MODE || 'smart').toLowerCase()
  return `${cfg.EMBEDDING_MODEL || '—'} · ${cfg.RERANKER_MODEL || '—'} · ${variant} variants`
}

export async function applyLocalStackPreset(prev) {
  return applyRecommendedPreset(prev)
}
