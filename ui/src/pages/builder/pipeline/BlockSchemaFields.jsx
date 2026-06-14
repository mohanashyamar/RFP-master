import PropTypes from 'prop-types'
import { SchemaFieldRenderer } from './SchemaFieldRenderer'

const resolveFieldValue = (blockId, blockData, field) => {
  if (blockId === 'retrieve' && field.key === 'mode') {
    return blockData?.mode || (blockData?.hybrid === false ? 'vector' : 'hybrid')
  }
  if (field.key === 'sources' && Array.isArray(blockData?.sources)) {
    return blockData.sources.join(', ')
  }
  return blockData?.[field.key]
}

export const BlockSchemaFields = ({
  blockId,
  blockData,
  schemaBlocks,
  disabled,
  onPatch,
  llmConfigured,
  showAdvanced = true,
}) => {
  const fields = schemaBlocks?.[blockId]?.fields || []
  const coreFields = fields.filter((field) => !field.advanced)
  const advancedFields = fields.filter((field) => field.advanced)

  const handleFieldChange = (field, value) => {
    if (blockId === 'retrieve' && field.key === 'mode') {
      onPatch({ mode: value, hybrid: value === 'hybrid' })
      return
    }
    if (field.key === 'sources' && typeof value === 'string') {
      const parts = value.split(',').map((part) => part.trim()).filter(Boolean)
      onPatch({ sources: parts.length ? parts : value })
      return
    }
    if (field.key === 'anchor_column' && typeof value === 'string') {
      onPatch({ anchor_column: value.trim() || null })
      return
    }
    onPatch({ [field.key]: value })
  }

  const isOptionDisabled = (field, optionValue) => {
    if (field.key === 'variant_mode' && optionValue === 'hyde' && !llmConfigured) {
      return true
    }
    return false
  }

  if (!coreFields.length && !advancedFields.length) return null

  return (
    <div className="space-y-3">
      {coreFields.map((field) => (
        <SchemaFieldRenderer
          key={field.key}
          field={field}
          value={resolveFieldValue(blockId, blockData, field)}
          disabled={disabled}
          isOptionDisabled={(optionValue) => isOptionDisabled(field, optionValue)}
          onChange={(_key, val) => handleFieldChange(field, val)}
        />
      ))}
      {showAdvanced && advancedFields.length > 0 && (
        <div className="space-y-3 pt-2 border-t border-slate-100">
          <p className="text-xs font-semibold text-slate-600 uppercase tracking-wide">Advanced</p>
          {advancedFields.map((field) => (
            <SchemaFieldRenderer
              key={field.key}
              field={field}
              value={resolveFieldValue(blockId, blockData, field)}
              disabled={disabled}
              isOptionDisabled={(optionValue) => isOptionDisabled(field, optionValue)}
              onChange={(_key, val) => handleFieldChange(field, val)}
            />
          ))}
        </div>
      )}
      {blockId === 'retrieve'
        && blockData?.variant_mode === 'hyde'
        && !llmConfigured && (
        <p className="text-xs text-amber-700">HyDE requires an LLM configured in Settings.</p>
      )}
    </div>
  )
}

BlockSchemaFields.propTypes = {
  blockId: PropTypes.string.isRequired,
  blockData: PropTypes.object,
  schemaBlocks: PropTypes.object,
  disabled: PropTypes.bool,
  onPatch: PropTypes.func.isRequired,
  llmConfigured: PropTypes.bool,
  showAdvanced: PropTypes.bool,
}
