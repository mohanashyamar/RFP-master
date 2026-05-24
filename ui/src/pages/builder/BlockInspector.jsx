import PropTypes from 'prop-types'
import { useState } from 'react'
import { StructureEditorPanel } from './StructureEditorPanel'

const BLOCK_FIELDS = {
  vector_store: [
    {
      key: 'provider',
      label: 'Database type',
      type: 'select',
      options: [
        { value: 'chroma', label: 'chroma', disabled: false, title: '' },
        { value: 'qdrant', label: 'qdrant', disabled: true, title: 'Qdrant is planned but not available yet.' },
      ],
    },
    { key: 'path_template', label: 'Path template', type: 'text' },
  ],
  embedding_default: [
    { key: 'model_id', label: 'Model', type: 'model', role: 'embedding' },
    { key: 'source', label: 'Source', type: 'select', options: ['offline_catalog', 'provider'] },
  ],
  rerank_default: [
    { key: 'model_id', label: 'Model', type: 'model', role: 'rerank' },
    { key: 'source', label: 'Source', type: 'select', options: ['offline_catalog', 'provider'] },
  ],
}

export const BlockInspector = ({
  blockId,
  blockData,
  onChange,
  offlineModels,
  disabled,
}) => {
  if (!blockId) {
    return (
      <p className="text-sm text-slate-500 p-4">Select a block on the canvas to configure it.</p>
    )
  }
  if (blockId === 'structure') {
    return <StructureInspector disabled={disabled} />
  }
  if (blockId === 'credentials') {
    return (
      <p className="text-sm text-slate-500 p-4">
        Manage API credentials in the Credentials panel below the canvas.
      </p>
    )
  }
  const fields = BLOCK_FIELDS[blockId] || []
  const values = blockData || {}
  const handleField = (key, value) => onChange({ ...values, [key]: value })
  return (
    <div className="p-4 space-y-3">
      {fields.map((field) => (
        <label key={field.key} className="block text-sm">
          <span className="font-medium text-slate-700">{field.label}</span>
          {field.type === 'select' && (
            <select
              className="mt-1 w-full border border-slate-300 rounded-lg px-2 py-1.5 text-sm"
              value={values[field.key] || selectOptionValue(field.options[0])}
              disabled={disabled}
              onChange={(e) => handleField(field.key, e.target.value)}
            >
              {field.options.map((opt) => (
                <option
                  key={selectOptionValue(opt)}
                  value={selectOptionValue(opt)}
                  disabled={selectOptionDisabled(opt)}
                  title={selectOptionTitle(opt)}
                >
                  {selectOptionLabel(opt)}
                </option>
              ))}
            </select>
          )}
          {field.type === 'text' && (
            <input
              type="text"
              className="mt-1 w-full border border-slate-300 rounded-lg px-2 py-1.5 text-sm"
              value={values[field.key] || ''}
              disabled={disabled}
              onChange={(e) => handleField(field.key, e.target.value)}
            />
          )}
          {field.type === 'model' && (
            <select
              className="mt-1 w-full border border-slate-300 rounded-lg px-2 py-1.5 text-sm"
              value={values[field.key] || ''}
              disabled={disabled}
              onChange={(e) => handleField(field.key, e.target.value)}
            >
              <option value="">— Select —</option>
              {(offlineModels[field.role] || []).map((m) => (
                <option key={m.id} value={m.id}>{m.label || m.id}</option>
              ))}
            </select>
          )}
        </label>
      ))}
    </div>
  )
}

const StructureInspector = ({ disabled }) => {
  const [error, setError] = useState('')
  return (
    <div className="min-h-[200px]">
      {error && (
        <p className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg p-2 m-2" role="alert">
          {error}
        </p>
      )}
      <StructureEditorPanel
        compact
        showHeader={false}
        setError={setError}
        busy={disabled}
      />
    </div>
  )
}

const selectOptionValue = (option) => (typeof option === 'string' ? option : option.value)
const selectOptionLabel = (option) => (typeof option === 'string' ? option : option.label)
const selectOptionDisabled = (option) => (typeof option === 'object' ? Boolean(option.disabled) : false)
const selectOptionTitle = (option) => (typeof option === 'object' ? option.title || '' : '')

BlockInspector.propTypes = {
  blockId: PropTypes.string,
  blockData: PropTypes.object,
  onChange: PropTypes.func,
  offlineModels: PropTypes.object,
  disabled: PropTypes.bool,
}

StructureInspector.propTypes = {
  disabled: PropTypes.bool,
}
