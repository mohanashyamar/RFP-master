import { useState } from 'react'
import { COPY, CORPUS_TAG_FIELDS } from '../../studio/copy'
import { MetadataFilterSelect } from './MetadataFilterSelect'
import PropTypes from 'prop-types'

const EMPTY_FILTERS = {
  filter_source: '',
  filter_doc_type: '',
  filter_team: '',
  filter_doc_year: '',
  filter_corpus_type: '',
  filter_business_unit: '',
}

export const emptySearchFilters = () => ({ ...EMPTY_FILTERS })

export const StudioSearchFilters = ({ filters, onChange, sourceOptions = [], projectId = '' }) => {
  const [open, setOpen] = useState(false)
  const setField = (key, value) => onChange({ ...filters, [key]: value })
  return (
    <div className="border border-slate-200 rounded-lg overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between px-4 py-2.5 text-sm font-medium text-slate-800 bg-slate-50 hover:bg-slate-100"
        aria-expanded={open}
      >
        {COPY.narrowSearchTitle}
        <span className="text-slate-400" aria-hidden>{open ? '▾' : '▸'}</span>
      </button>
      {open && (
        <div className="p-4 space-y-3 border-t border-slate-200">
          <p className="text-xs text-slate-500">{COPY.narrowSearchHint}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-sm sm:col-span-2">
              <span className="text-slate-700 font-medium">Source file</span>
              <select
                value={filters.filter_source}
                onChange={(e) => setField('filter_source', e.target.value)}
                className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-1.5 text-sm bg-white"
              >
                <option value="">Any file</option>
                {sourceOptions.map((name) => (
                  <option key={name} value={name}>{name}</option>
                ))}
              </select>
            </label>
            <MetadataFilterSelect
              projectId={projectId}
              field="doc_type"
              label="Document type"
              value={filters.filter_doc_type}
              onChange={(v) => setField('filter_doc_type', v)}
            />
            {CORPUS_TAG_FIELDS.map(({ key, label }) => {
              const field = `filter_${key}`
              return (
                <MetadataFilterSelect
                  key={field}
                  projectId={projectId}
                  field={key}
                  label={label}
                  value={filters[field] || ''}
                  onChange={(v) => setField(field, v)}
                />
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}

StudioSearchFilters.propTypes = {
  filters: PropTypes.shape({
    filter_doc_type: PropTypes.string,
    filter_source: PropTypes.string,
  }).isRequired,
  onChange: PropTypes.func.isRequired,
  projectId: PropTypes.string,
  sourceOptions: PropTypes.arrayOf(PropTypes.string),
}
