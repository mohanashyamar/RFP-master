import { useState } from 'react'
import { COPY, CORPUS_TAG_FIELDS } from '../../studio/copy'
import {
  EMPTY_SEARCH_FILTERS,
  isTabularSearchContext,
  TABULAR_SEARCH_FILTER_FIELDS,
} from '../../studio/query-contract'
import { MetadataFilterSelect } from './MetadataFilterSelect'
import PropTypes from 'prop-types'

export const emptySearchFilters = () => ({ ...EMPTY_SEARCH_FILTERS })

export const StudioSearchFilters = ({ filters, onChange, sourceOptions = [], projectId = '' }) => {
  const [open, setOpen] = useState(false)
  const setField = (key, value) => onChange({ ...filters, [key]: value })
  const showTabularFilters = isTabularSearchContext(filters)
  return (
    <div className="border border-slate-200 rounded-lg overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between px-4 py-2.5 text-sm font-medium text-slate-800 bg-slate-50 hover:bg-slate-100"
        aria-expanded={open}
      >
        {COPY.narrowSearchTitle}
        <span className="text-slate-500" aria-hidden>{open ? '▾' : '▸'}</span>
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
          {showTabularFilters && (
            <div className="space-y-3 border-t border-slate-100 pt-3">
              <p className="text-xs font-medium text-slate-600">Tabular corpus filters</p>
              <div className="grid gap-3 sm:grid-cols-2">
                {TABULAR_SEARCH_FILTER_FIELDS.map(({ key, label }) => (
                  <label key={key} className="block text-sm">
                    <span className="text-slate-700 font-medium">{label}</span>
                    <input
                      type="text"
                      value={filters[key] || ''}
                      onChange={(e) => setField(key, e.target.value)}
                      className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-1.5 text-sm"
                    />
                  </label>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

StudioSearchFilters.propTypes = {
  filters: PropTypes.shape({
    filter_source: PropTypes.string,
    filter_doc_type: PropTypes.string,
    filter_team: PropTypes.string,
    filter_doc_year: PropTypes.string,
    filter_corpus_type: PropTypes.string,
    filter_business_unit: PropTypes.string,
    filter_sheet_name: PropTypes.string,
    filter_chunk_kind: PropTypes.string,
    filter_group_label: PropTypes.string,
    filter_absent_in: PropTypes.string,
    filter_period: PropTypes.string,
  }).isRequired,
  onChange: PropTypes.func.isRequired,
  projectId: PropTypes.string,
  sourceOptions: PropTypes.arrayOf(PropTypes.string),
}
