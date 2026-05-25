import { useEffect, useState } from 'react'
import { fetchMetadataValues } from '../../studio/api'
import PropTypes from 'prop-types'

export const MetadataFilterSelect = ({
  projectId,
  field,
  label,
  value,
  onChange,
  allowCustom = true,
}) => {
  const [options, setOptions] = useState([])

  useEffect(() => {
    if (!projectId) {
      setOptions([])
      return
    }
    let cancelled = false
    fetchMetadataValues(projectId, field)
      .then((data) => {
        if (!cancelled) setOptions(data.values || [])
      })
      .catch(() => {
        if (!cancelled) setOptions([])
      })
    return () => {
      cancelled = true
    }
  }, [projectId, field])

  if (!projectId) {
    return (
      <label className="block text-sm">
        <span className="text-slate-700 font-medium">{label}</span>
        <input
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-1.5 text-sm"
        />
      </label>
    )
  }

  return (
    <label className="block text-sm">
      <span className="text-slate-700 font-medium">{label}</span>
      <input
        type="text"
        list={`metadata-${field}-${projectId}`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-1.5 text-sm bg-white"
        placeholder={options.length ? 'Select or type…' : 'Type to filter…'}
      />
      <datalist id={`metadata-${field}-${projectId}`}>
        {options.map((opt) => (
          <option key={opt} value={opt} />
        ))}
      </datalist>
      {!allowCustom && options.length === 0 && (
        <span className="text-xs text-slate-500 mt-0.5 block">No indexed values yet</span>
      )}
    </label>
  )
}

MetadataFilterSelect.propTypes = {
  allowCustom: PropTypes.any,
  field: PropTypes.any,
  label: PropTypes.string,
  onChange: PropTypes.func,
  projectId: PropTypes.string,
  value: PropTypes.any,
}
