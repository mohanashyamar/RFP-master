import { useEffect, useState } from 'react'
import {
  applyHigherAccuracyPreset,
  applyRecommendedPreset,
  inferPresetLabel,
  activeStackSummary,
  loadInferencePresets,
  PRESET_RECOMMENDED,
  PRESET_HIGHER_ACCURACY,
} from './inference-presets'
import { LOCAL_INDEX_NOTE } from './inference-stack'
import PropTypes from 'prop-types'

export function LocalInferencePanel({ cfg, setCfg }) {
  const [presetsById, setPresetsById] = useState(null)
  const [loadError, setLoadError] = useState(null)

  useEffect(() => {
    let cancelled = false
    loadInferencePresets()
      .then((rows) => {
        if (!cancelled) {
          setPresetsById(rows)
          setLoadError(null)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setLoadError(err?.message || 'Failed to load inference presets')
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  const activePreset = inferPresetLabel(cfg, presetsById)
  const recommended = presetsById?.[PRESET_RECOMMENDED]
  const higherAccuracy = presetsById?.[PRESET_HIGHER_ACCURACY]

  const handleRecommended = async () => {
    const next = await applyRecommendedPreset(cfg)
    setCfg(next)
  }

  const handleHigherAccuracy = async () => {
    const next = await applyHigherAccuracyPreset(cfg)
    setCfg(next)
  }

  return (
    <div className="space-y-4">
      <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2 leading-relaxed">
        <strong className="font-medium">Model-server stack</strong> — {LOCAL_INDEX_NOTE}
      </p>
      <div className="rounded-lg border border-emerald-200 bg-emerald-50/80 px-3 py-3 space-y-3">
        <p className="text-xs font-semibold text-emerald-900">Retrieval preset</p>
        <p className="text-xs text-emerald-800 leading-relaxed">
          Presets are loaded from models/search_stacks.json via the API. Save settings after changing
          models; re-ingest when the embedding model changes.
        </p>
        {loadError && (
          <p className="text-xs text-red-700" role="alert">
            {loadError}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <PresetButton
            title={recommended?.label || 'Recommended'}
            subtitle={recommended?.subtitle || 'Loading…'}
            primary
            disabled={!recommended}
            selected={(cfg.RETRIEVAL_PRESET || '').toLowerCase() === PRESET_RECOMMENDED}
            onClick={handleRecommended}
          />
          <PresetButton
            title={higherAccuracy?.label || 'Higher-accuracy'}
            subtitle={higherAccuracy?.subtitle || 'Loading…'}
            disabled={!higherAccuracy}
            selected={(cfg.RETRIEVAL_PRESET || '').toLowerCase() === PRESET_HIGHER_ACCURACY}
            onClick={handleHigherAccuracy}
          />
        </div>
      </div>
      <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-700">
        <p className="font-medium text-slate-900">Active: {activePreset}</p>
        <p className="mt-1 font-mono text-[11px] text-slate-600">{activeStackSummary(cfg)}</p>
      </div>
    </div>
  )
}

function PresetButton({ title, subtitle, primary, selected, disabled, onClick }) {
  const base = primary
    ? 'bg-emerald-600 text-white hover:bg-emerald-700'
    : 'bg-emerald-100 text-emerald-950 hover:bg-emerald-200'
  const ring = selected ? 'ring-2 ring-emerald-500 ring-offset-1' : ''
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={`px-3 py-2 text-xs font-medium rounded-lg flex flex-col items-start gap-0.5 text-left max-w-full sm:max-w-sm disabled:opacity-50 ${base} ${ring}`}
    >
      <span className="font-semibold">{title}</span>
      <span className={`text-[11px] font-normal leading-snug ${primary ? 'opacity-95' : ''}`}>{subtitle}</span>
    </button>
  )
}

LocalInferencePanel.propTypes = {
  cfg: PropTypes.object.isRequired,
  setCfg: PropTypes.func.isRequired,
}
PresetButton.propTypes = {
  onClick: PropTypes.func.isRequired,
  primary: PropTypes.bool,
  selected: PropTypes.bool.isRequired,
  disabled: PropTypes.bool,
  subtitle: PropTypes.string,
  title: PropTypes.string.isRequired,
}
