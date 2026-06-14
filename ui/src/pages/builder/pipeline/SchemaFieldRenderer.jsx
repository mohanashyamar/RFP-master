import PropTypes from 'prop-types'

const optionValue = (option) => (typeof option === 'string' ? option : option.value)
const optionLabel = (option) => (typeof option === 'string' ? option : option.label)

export const SchemaFieldRenderer = ({
  field,
  value,
  disabled,
  onChange,
  isOptionDisabled,
}) => {
  if (!field) return null
  const fieldId = field.key

  if (field.type === 'checkbox') {
    const checked = value !== undefined && value !== null ? Boolean(value) : Boolean(field.default)
    return (
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={checked}
          disabled={disabled}
          onChange={(e) => onChange(fieldId, e.target.checked)}
        />
        <span className="text-slate-700">{field.label}</span>
      </label>
    )
  }

  if (field.type === 'select') {
    return (
      <label className="block">
        <span className="block text-slate-700">{field.label}</span>
        {field.help && <span className="text-xs text-slate-500 block mt-0.5">{field.help}</span>}
        <select
          className="mt-1 w-full border rounded px-2 py-1"
          value={value ?? field.default ?? optionValue(field.options?.[0])}
          disabled={disabled}
          onChange={(e) => onChange(fieldId, e.target.value)}
        >
          {(field.options || []).map((opt) => {
            const optValue = optionValue(opt)
            const optDisabled = isOptionDisabled?.(optValue)
            return (
              <option key={optValue} value={optValue} disabled={optDisabled}>
                {optionLabel(opt)}{optDisabled ? ' (requires LLM)' : ''}
              </option>
            )
          })}
        </select>
      </label>
    )
  }

  if (field.type === 'integer') {
    return (
      <label className="block">
        <span className="block text-slate-700">{field.label}</span>
        <input
          type="number"
          className="mt-1 w-full border rounded px-2 py-1"
          min={field.min}
          max={field.max}
          value={value ?? field.default ?? ''}
          disabled={disabled}
          onChange={(e) => onChange(fieldId, Number(e.target.value))}
        />
      </label>
    )
  }

  if (field.type === 'float') {
    return (
      <label className="block">
        <span className="block text-slate-700">{field.label}</span>
        <input
          type="number"
          className="mt-1 w-full border rounded px-2 py-1"
          min={field.min}
          max={field.max}
          step={field.step ?? 0.01}
          value={value ?? field.default ?? ''}
          disabled={disabled}
          onChange={(e) => onChange(fieldId, Number(e.target.value))}
        />
      </label>
    )
  }

  return (
    <label className="block">
      <span className="block text-slate-700">{field.label}</span>
      {field.help && <span className="text-xs text-slate-500 block mt-0.5">{field.help}</span>}
      <input
        type="text"
        className="mt-1 w-full border rounded px-2 py-1"
        value={Array.isArray(value) ? value.join(', ') : (value ?? field.default ?? '')}
        disabled={disabled}
        onChange={(e) => {
          const raw = e.target.value
          const next = field.array
            ? raw.split(',').map((part) => part.trim()).filter(Boolean)
            : raw
          onChange(fieldId, next)
        }}
      />
    </label>
  )
}

SchemaFieldRenderer.propTypes = {
  field: PropTypes.object,
  value: PropTypes.oneOfType([
    PropTypes.string,
    PropTypes.number,
    PropTypes.bool,
    PropTypes.arrayOf(PropTypes.string),
  ]),
  disabled: PropTypes.bool,
  onChange: PropTypes.func.isRequired,
  isOptionDisabled: PropTypes.func,
}
