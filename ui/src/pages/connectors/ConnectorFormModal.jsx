import { useEffect, useState } from 'react'
import PropTypes from 'prop-types'
import { CONNECTOR_TYPE_LIST, getConnectorSchema } from './connector-schemas'

const initConfigValues = (schema, existingConfig = {}) => {
  const out = {}
  for (const field of schema.configFields) {
    const raw = existingConfig[field.key]
    if (field.type === 'csv') {
      out[field.key] = Array.isArray(raw) ? raw.join(', ') : String(raw || '')
    } else if (field.type === 'checkbox') {
      out[field.key] = raw !== undefined ? Boolean(raw) : Boolean(field.defaultValue)
    } else if (raw !== undefined && raw !== null) {
      out[field.key] = String(raw)
    } else if (field.defaultValue !== undefined) {
      out[field.key] = String(field.defaultValue)
    } else {
      out[field.key] = ''
    }
  }
  return out
}

export function ConnectorFormModal({ open, initialConnector, saving, onClose, onSubmit }) {
  const isEditing = Boolean(initialConnector)
  const [connectorType, setConnectorType] = useState(
    initialConnector?.connector_type || 'google_drive',
  )
  const [name, setName] = useState(initialConnector?.name || '')
  const [syncInterval, setSyncInterval] = useState(
    String(initialConnector?.sync_interval_minutes ?? 0),
  )
  const [configValues, setConfigValues] = useState(() =>
    initConfigValues(getConnectorSchema(initialConnector?.connector_type || 'google_drive'), initialConnector?.config),
  )
  const [credValues, setCredValues] = useState({})

  useEffect(() => {
    if (!open) return
    const type = initialConnector?.connector_type || 'google_drive'
    setConnectorType(type)
    setName(initialConnector?.name || '')
    setSyncInterval(String(initialConnector?.sync_interval_minutes ?? 0))
    setConfigValues(initConfigValues(getConnectorSchema(type), initialConnector?.config))
    setCredValues({})
  }, [open, initialConnector])

  if (!open) return null

  const schema = getConnectorSchema(connectorType)

  const handleTypeChange = (nextType) => {
    setConnectorType(nextType)
    setConfigValues(initConfigValues(getConnectorSchema(nextType), {}))
    setCredValues({})
  }

  const handleSubmit = (event) => {
    event.preventDefault()
    const parsedConfig = {}
    for (const field of schema.configFields) {
      const val = configValues[field.key]
      if (field.type === 'number') {
        if (val !== '' && val !== undefined) parsedConfig[field.key] = Number(val)
      } else if (field.type === 'checkbox') {
        parsedConfig[field.key] = Boolean(val)
      } else if (field.type === 'csv') {
        const items = String(val || '')
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean)
        if (items.length > 0) parsedConfig[field.key] = items
      } else if (String(val || '').trim()) {
        parsedConfig[field.key] = String(val).trim()
      }
    }

    const parsedCreds = {}
    for (const field of schema.credentialFields) {
      const val = String(credValues[field.key] || '').trim()
      if (val) parsedCreds[field.key] = val
    }

    const payload = {
      name: name.trim(),
      config: parsedConfig,
      sync_interval_minutes: Math.max(0, Number(syncInterval) || 0),
    }
    if (!isEditing) {
      payload.connector_type = connectorType
      payload.credentials = parsedCreds
    } else if (Object.keys(parsedCreds).length > 0) {
      payload.credentials = parsedCreds
    }
    onSubmit(payload)
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={isEditing ? 'Edit connector' : 'Add connector'}
    >
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto"
      >
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-slate-900">
            {isEditing ? 'Edit connector' : 'Add data-source connector'}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="text-sm text-slate-500 hover:text-slate-700"
          >
            Close
          </button>
        </div>

        <div className="space-y-1">
          <label className="block text-xs font-medium text-slate-700" htmlFor="connector-type">
            Connector Type
          </label>
          <select
            id="connector-type"
            disabled={isEditing}
            value={connectorType}
            onChange={(e) => handleTypeChange(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
          >
            {CONNECTOR_TYPE_LIST.map((item) => (
              <option key={item.type} value={item.type}>
                {item.label}
              </option>
            ))}
          </select>
          <p className="text-xs text-slate-500">{schema.description}</p>
        </div>

        <div className="space-y-1">
          <label className="block text-xs font-medium text-slate-700" htmlFor="connector-name">
            Connector Name
          </label>
          <input
            id="connector-name"
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={`My ${schema.label} Source`}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        {schema.configFields.map((field) => (
          <div key={field.key} className="space-y-1">
            {field.type === 'checkbox' ? (
              <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={Boolean(configValues[field.key])}
                  onChange={(e) =>
                    setConfigValues((prev) => ({ ...prev, [field.key]: e.target.checked }))
                  }
                />
                {field.label}
              </label>
            ) : (
              <>
                <label className="block text-xs font-medium text-slate-700" htmlFor={`cfg-${field.key}`}>
                  {field.label}
                </label>
                <input
                  id={`cfg-${field.key}`}
                  type={field.type === 'csv' ? 'text' : field.type}
                  required={Boolean(field.required)}
                  value={configValues[field.key] ?? ''}
                  onChange={(e) =>
                    setConfigValues((prev) => ({ ...prev, [field.key]: e.target.value }))
                  }
                  placeholder={field.placeholder}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </>
            )}
          </div>
        ))}

        {schema.credentialFields.map((field) => (
          <div key={field.key} className="space-y-1">
            <label className="block text-xs font-medium text-slate-700" htmlFor={`cred-${field.key}`}>
              {field.label}
              {isEditing ? ' (leave blank to keep existing)' : ''}
            </label>
            <input
              id={`cred-${field.key}`}
              type="password"
              autoComplete="off"
              required={!isEditing && Boolean(field.requiredOnCreate)}
              value={credValues[field.key] || ''}
              onChange={(e) =>
                setCredValues((prev) => ({ ...prev, [field.key]: e.target.value }))
              }
              placeholder={field.placeholder}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        ))}

        <div className="space-y-1">
          <label className="block text-xs font-medium text-slate-700" htmlFor="sync-interval">
            Sync Interval (minutes, 0 = manual)
          </label>
          <input
            id="sync-interval"
            type="number"
            min="0"
            max="43200"
            value={syncInterval}
            onChange={(e) => setSyncInterval(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {saving ? 'Saving…' : isEditing ? 'Save changes' : 'Create connector'}
          </button>
        </div>
      </form>
    </div>
  )
}

ConnectorFormModal.propTypes = {
  open: PropTypes.bool.isRequired,
  initialConnector: PropTypes.object,
  saving: PropTypes.bool,
  onClose: PropTypes.func.isRequired,
  onSubmit: PropTypes.func.isRequired,
}
