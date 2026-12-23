/** Retrieval output tuning presets. Balanced matches kernel recommended defaults. */

export const TUNING_STRICT = 'strict'
export const TUNING_BALANCED = 'balanced'
export const TUNING_PERMISSIVE = 'permissive'

export const TUNING_PRESET_OPTIONS = [
  {
    id: TUNING_STRICT,
    label: 'Strict matching',
    description: 'Retrieval confidence preset — fewer results, only very confident matches',
    updates: {
      RETRIEVAL_CONFIDENCE_THRESHOLD: '0.65',
      RERANK_POOL_MULTIPLIER: '3',
      VECTOR_FETCH_PER_QUERY: '8',
      RESCUE_MODE: 'off',
    },
  },
  {
    id: TUNING_BALANCED,
    label: 'Balanced',
    description: 'Default — good starting point for most queries',
    updates: {
      RETRIEVAL_CONFIDENCE_THRESHOLD: '0.45',
      RERANK_POOL_MULTIPLIER: '4',
      VECTOR_FETCH_PER_QUERY: '10',
      RESCUE_MODE: 'auto',
    },
  },
  {
    id: TUNING_PERMISSIVE,
    label: 'Permissive',
    description: 'More results — may include weaker matches',
    updates: {
      RETRIEVAL_CONFIDENCE_THRESHOLD: '0.45',
      RERANK_POOL_MULTIPLIER: '5',
      VECTOR_FETCH_PER_QUERY: '12',
      RESCUE_MODE: 'on',
    },
  },
]

export function applyTuningPreset(prev, presetId) {
  const preset = TUNING_PRESET_OPTIONS.find(p => p.id === presetId)
  if (!preset) return prev
  return { ...prev, ...preset.updates }
}

export function inferTuningPresetLabel(cfg) {
  const thresh = Number.parseFloat(cfg.RETRIEVAL_CONFIDENCE_THRESHOLD || '0.45')
  if (thresh >= 0.6) return 'Strict matching'
  const rescue = String(cfg.RESCUE_MODE || '').toLowerCase()
  if (thresh <= 0.5 && rescue === 'on') return 'Permissive'
  return 'Balanced'
}
