import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { getOrgIngestConfig, patchOrgIngestConfig } from '../../lib/org-admin-api'

const LIMIT_FIELDS = [
  { key: 'chunk_quota', label: 'Chunk quota (0 = unlimited)', type: 'number' },
  { key: 'max_file_bytes', label: 'Max parsed file bytes', type: 'number' },
  { key: 'max_section_bytes', label: 'Max parsed section bytes', type: 'number' },
  { key: 'max_concurrent_jobs', label: 'Max concurrent ingest jobs', type: 'number' },
  { key: 'max_files_per_start', label: 'Max files per ingest start', type: 'number' },
  { key: 'max_staged_bytes', label: 'Max staged bytes per start', type: 'number' },
]

const formatBytes = (value) => {
  const n = Number(value)
  if (!Number.isFinite(n) || n <= 0) return '0'
  if (n >= 1024 * 1024 * 1024) return `${(n / (1024 * 1024 * 1024)).toFixed(1)} GiB`
  if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MiB`
  if (n >= 1024) return `${(n / 1024).toFixed(1)} KiB`
  return String(n)
}

export const OrgIngestConfigPanel = ({ orgId, readOnly }) => {
  const [config, setConfig] = useState(null)
  const [extensionsText, setExtensionsText] = useState('')
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState('')
  const [panelMessage, setPanelMessage] = useState('')

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getOrgIngestConfig(orgId)
    setConfig(res)
    setExtensionsText((res.allowed_extensions || []).join(', '))
  }, [orgId])

  useEffect(() => {
    refresh().catch((e) => setPanelError(e.message))
  }, [refresh])

  const handleSave = async () => {
    if (!orgId || !config || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      const extensions = extensionsText
        .split(/[,\s]+/)
        .map((item) => item.trim().toLowerCase().replace(/^\./, ''))
        .filter(Boolean)
      const body = {}
      for (const field of LIMIT_FIELDS) {
        body[field.key] = Number(config[field.key])
      }
      body.allowed_extensions = extensions
      const res = await patchOrgIngestConfig(orgId, body)
      setConfig(res)
      setExtensionsText((res.allowed_extensions || []).join(', '))
      setPanelMessage('Ingest limits saved.')
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleReset = async () => {
    if (!orgId || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      const res = await patchOrgIngestConfig(orgId, { reset_to_platform_defaults: true })
      setConfig(res)
      setExtensionsText((res.allowed_extensions || []).join(', '))
      setPanelMessage('Reset to platform defaults.')
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  if (!orgId) return null
  if (!config) {
    return <p className="text-sm text-slate-500">Loading ingest limits…</p>
  }

  return (
    <div className="border border-slate-200 rounded-xl p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Ingest limits</h3>
      <p className="text-xs text-slate-500">
        Per-organization quotas and parse guards.
        {config.configured ? '' : ' Currently using platform defaults.'}
      </p>
      {panelMessage && (
        <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
          {panelMessage}
        </p>
      )}
      {panelError && (
        <p className="text-xs text-red-800 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
          {panelError}
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        {LIMIT_FIELDS.map((field) => (
          <label key={field.key} className="block text-xs text-slate-600 space-y-1">
            <span>{field.label}</span>
            <input
              type="number"
              min={field.key === 'chunk_quota' ? 0 : 1}
              disabled={readOnly || panelBusy}
              value={config[field.key] ?? ''}
              onChange={(e) =>
                setConfig((prev) => ({ ...prev, [field.key]: e.target.value }))
              }
              className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm disabled:bg-slate-50"
            />
            {(field.key === 'max_file_bytes' || field.key === 'max_staged_bytes') && (
              <span className="text-slate-500">{formatBytes(config[field.key])}</span>
            )}
          </label>
        ))}
      </div>
      <label className="block text-xs text-slate-600 space-y-1">
        <span>Allowed file extensions (comma-separated)</span>
        <input
          type="text"
          disabled={readOnly || panelBusy}
          value={extensionsText}
          onChange={(e) => setExtensionsText(e.target.value)}
          placeholder="pdf, docx, txt, md"
          className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm disabled:bg-slate-50"
        />
      </label>
      {!readOnly && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={panelBusy}
            onClick={handleSave}
            className="text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md hover:bg-indigo-700 disabled:opacity-50"
          >
            Save limits
          </button>
          <button
            type="button"
            disabled={panelBusy}
            onClick={handleReset}
            className="text-xs px-3 py-1.5 border border-slate-300 rounded-md hover:bg-slate-50 disabled:opacity-50"
          >
            Reset to platform defaults
          </button>
        </div>
      )}
    </div>
  )
}

OrgIngestConfigPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgIngestConfigPanel.defaultProps = {
  orgId: '',
  readOnly: false,
}
