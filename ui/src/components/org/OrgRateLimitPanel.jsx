import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { getOrgRateLimits, patchOrgRateLimits } from '../../lib/org-admin-api'

const LIMIT_FIELDS = [
  { key: 'general_per_minute', label: 'General API (per minute)' },
  { key: 'login_per_minute', label: 'Login attempts (per minute)' },
  { key: 'ingest_start_per_minute', label: 'Ingest start per project (per minute)' },
  { key: 'ingest_org_start_per_minute', label: 'Ingest start per org (per minute)' },
]

export const OrgRateLimitPanel = ({ orgId, readOnly }) => {
  const [limits, setLimits] = useState(null)
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState('')
  const [panelMessage, setPanelMessage] = useState('')

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getOrgRateLimits(orgId)
    setLimits(res)
  }, [orgId])

  useEffect(() => {
    refresh().catch((e) => setPanelError(e.message))
  }, [refresh])

  const handleSave = async () => {
    if (!orgId || !limits || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      const body = {}
      for (const field of LIMIT_FIELDS) {
        body[field.key] = Number(limits[field.key])
      }
      const res = await patchOrgRateLimits(orgId, body)
      setLimits(res)
      setPanelMessage('Rate limits saved.')
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleTier = async (tier) => {
    if (!orgId || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      const res = await patchOrgRateLimits(orgId, { tier })
      setLimits(res)
      setPanelMessage(`Applied ${tier} tier preset.`)
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  if (!orgId) return null
  if (!limits) {
    return <p className="text-sm text-slate-500">Loading rate limits…</p>
  }

  const presets = limits.tier_presets || {}

  return (
    <div className="border border-slate-200 rounded-xl p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">API rate limits</h3>
      <p className="text-xs text-slate-500">
        Per-organization throughput caps. Unset values use platform defaults until you save.
        {limits.configured ? '' : ' Currently using platform defaults.'}
      </p>
      {panelMessage && (
        <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
          {panelMessage}
        </p>
      )}
      {panelError && (
        <p className="text-xs text-red-800 bg-red-50 border border-red-200 rounded-lg px-3 py-2" role="alert">
          {panelError}
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        {LIMIT_FIELDS.map((field) => (
          <label key={field.key} className="block text-xs text-slate-600">
            <span className="font-medium text-slate-800">{field.label}</span>
            <input
              type="number"
              min={1}
              disabled={readOnly || panelBusy}
              value={limits[field.key] ?? ''}
              onChange={(e) =>
                setLimits((prev) => ({ ...prev, [field.key]: Number(e.target.value) }))
              }
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm disabled:opacity-50"
            />
          </label>
        ))}
      </div>
      {!readOnly && (
        <div className="flex flex-wrap gap-2 items-center">
          <button
            type="button"
            disabled={panelBusy}
            onClick={handleSave}
            className="text-xs px-3 py-1.5 rounded-md bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            Save limits
          </button>
          {Object.keys(presets).map((tier) => (
            <button
              key={tier}
              type="button"
              disabled={panelBusy}
              onClick={() => handleTier(tier)}
              className="text-xs px-3 py-1.5 rounded-md border border-slate-300 hover:bg-slate-50 disabled:opacity-50 capitalize"
            >
              {tier}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

OrgRateLimitPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}
