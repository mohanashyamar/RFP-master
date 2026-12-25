import { useState } from 'react'
import { COPY, CORPUS_TAG_FIELDS } from '../../studio/copy'
import PropTypes from 'prop-types'

export const StudioCorpusTags = ({
  tags = {},
  onChange,
  enrichMetadata = false,
  onEnrichChange,
  canEnrich = false,
}) => {
  const [open, setOpen] = useState(false)
  const handleTag = (key, value) => {
    onChange({ ...tags, [key]: value })
  }
  return (
    <div className="border border-slate-200 rounded-lg overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between px-4 py-3 text-sm font-medium text-slate-800 bg-slate-50 hover:bg-slate-100"
        aria-expanded={open}
      >
        {COPY.documentLabelsTitle}
        <span className="text-slate-500" aria-hidden>{open ? '▾' : '▸'}</span>
      </button>
      {open && (
        <div className="p-4 space-y-3 border-t border-slate-200">
          <p className="text-xs text-slate-500">{COPY.documentLabelsHint}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            {CORPUS_TAG_FIELDS.map(({ key, label }) => (
              <label key={key} className="block text-sm">
                <span className="text-slate-700 font-medium">{label}</span>
                <input
                  type="text"
                  value={tags[key] || ''}
                  onChange={(e) => handleTag(key, e.target.value)}
                  className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-1.5 text-sm"
                />
              </label>
            ))}
          </div>
          <label className="flex items-start gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={enrichMetadata}
              disabled={!canEnrich}
              onChange={(e) => onEnrichChange(e.target.checked)}
              className="mt-1"
            />
            <span>
              {COPY.enrichToggleLabel}
              {!canEnrich && (
                <span className="block text-xs text-slate-500 mt-0.5">{COPY.enrichToggleDisabled}</span>
              )}
            </span>
          </label>
        </div>
      )}
    </div>
  )
}

StudioCorpusTags.propTypes = {
  canEnrich: PropTypes.bool,
  enrichMetadata: PropTypes.bool,
  onChange: PropTypes.func.isRequired,
  onEnrichChange: PropTypes.func.isRequired,
  tags: PropTypes.object,
}
