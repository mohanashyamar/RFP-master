import PropTypes from 'prop-types'
import { useState } from 'react'
import { formatModelDropdownLabel } from '../../studio/model-catalog-api'
import { StructureEditorPanel } from './StructureEditorPanel'
import { VectorStoreInspector } from './VectorStoreInspector'

const BLOCK_FIELDS = {
  embedding_default: [
    { key: 'model_id', label: 'Model', type: 'model', role: 'embedding' },
    { key: 'source', label: 'Source', type: 'select', options: ['offline_catalog', 'provider'] },
  ],
  rerank_default: [
    { key: 'model_id', label: 'Model', type: 'model', role: 'rerank' },
    { key: 'source', label: 'Source', type: 'select', options: ['offline_catalog', 'provider'] },
  ],
}

const cloudProviderLabelForModel = (provider) => {
  if (provider === 'cohere_cloud') return 'Cohere Cloud'
  if (provider === 'jina_cloud') return 'Jina Cloud'
  return 'Cloud / online'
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
  if (blockId === 'vector_store') {
    return <VectorStoreInspector />
  }
  const fields = BLOCK_FIELDS[blockId] || []
  const values = blockData || {}
  const handleField = (key, value) => onChange({ ...values, [key]: value })
  const modelField = fields.find((field) => field.type === 'model')
  const selectedModel = modelField
    ? (offlineModels[modelField.role] || []).find((m) => m.id === values[modelField.key])
    : null
  const needsCloudKey = Boolean(selectedModel?.needs_connection)
  const cloudProviderLabel = cloudProviderLabelForModel(selectedModel?.provider)
  return (
    <div className="p-4 space-y-3">
      {needsCloudKey && (
        <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
          {cloudProviderLabel} — organization API key required. Connect the model under Cloud inference models below.
        </p>
      )}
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
            <>
              {!(offlineModels[field.role] || []).length && (
                <p className="mt-1 text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded px-2 py-1.5">
                  No active models are available for this role. Ask your vendor to register and activate models in the catalog.
                </p>
              )}
              <select
                className="mt-1 w-full border border-slate-300 rounded-lg px-2 py-1.5 text-sm"
                value={values[field.key] || ''}
                disabled={disabled || !(offlineModels[field.role] || []).length}
                onChange={(e) => handleField(field.key, e.target.value)}
              >
                <option value="">— Select —</option>
                {(offlineModels[field.role] || []).map((m) => (
                  <option key={m.id} value={m.id}>{formatModelDropdownLabel(m)}</option>
                ))}
              </select>
            </>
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
