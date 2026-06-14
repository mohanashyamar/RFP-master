import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { getAdminOrgFeatures, patchAdminOrgFeatures } from '../../lib/admin-org-api'

const BOOL_FIELDS = [
  { key: 'retrieval_rescue_enabled', label: 'Retrieval rescue mode' },
  { key: 'pii_redaction_enabled', label: 'PII response redaction' },
  { key: 'metadata_enrichment_enabled', label: 'Ingest metadata enrichment' },
  { key: 'quarantine_suspicious', label: 'Quarantine suspicious uploads' },
  { key: 'mcp_local_inference_required', label: 'MCP requires local inference' },
]

export const AdminOrgFeaturesPanel = ({ orgId }) => {
  const [features, setFeatures] = useState(null)
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState('')
  const [panelMessage, setPanelMessage] = useState('')

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getAdminOrgFeatures(orgId)
    setFeatures(res)
  }, [orgId])

  useEffect(() => {
    refresh().catch((e) => setPanelError(e.message))
  }, [refresh])

  const handleSave = async () => {
    if (!orgId || !features) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      const body = {}
      for (const field of BOOL_FIELDS) {
        body[field.key] = Boolean(features[field.key])
      }
      body.retrieval_audit_mode = features.retrieval_audit_mode || 'auto'
      const res = await patchAdminOrgFeatures(orgId, body)
      setFeatures(res)
      setPanelMessage('Feature flags saved.')
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleReset = async () => {
    if (!orgId) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      const res = await patchAdminOrgFeatures(orgId, { reset_to_platform_defaults: true })
      setFeatures(res)
      setPanelMessage('Reset to platform defaults.')
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  if (!orgId) return null
  if (!features) {
    return <p className="text-sm text-slate-500">Loading feature flags…</p>
  }

  return (
    <div className="border border-slate-200 rounded-lg p-3 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Platform feature flags</h3>
      <p className="text-xs text-slate-500">
        Per-organization runtime toggles (platform admin only).
        {features.configured ? '' : ' Using platform env defaults until saved.'}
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
      <label className="block text-xs text-slate-600 space-y-1">
        <span>Retrieval audit mode</span>
        <select
          disabled={panelBusy}
          value={features.retrieval_audit_mode || 'auto'}
          onChange={(e) => setFeatures((prev) => ({ ...prev, retrieval_audit_mode: e.target.value }))}
          className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm"
        >
          <option value="off">Off</option>
          <option value="auto">Auto</option>
          <option value="on">On</option>
        </select>
      </label>
      <div className="space-y-2">
        {BOOL_FIELDS.map((field) => (
          <label key={field.key} className="flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              disabled={panelBusy}
              checked={Boolean(features[field.key])}
              onChange={(e) =>
                setFeatures((prev) => ({ ...prev, [field.key]: e.target.checked }))
              }
            />
            {field.label}
          </label>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={panelBusy}
          onClick={handleSave}
          className="text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md hover:bg-indigo-700 disabled:opacity-50"
        >
          Save flags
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
    </div>
  )
}

AdminOrgFeaturesPanel.propTypes = {
  orgId: PropTypes.string,
}

AdminOrgFeaturesPanel.defaultProps = {
  orgId: '',
}
