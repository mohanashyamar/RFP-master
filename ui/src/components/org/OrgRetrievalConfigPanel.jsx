import PropTypes from 'prop-types'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { RetrievalSettingsCard } from '../../pages/settings/RetrievalSettingsCard'
import { buildSavePayloadDirty } from '../../pages/settings/settings-keys'
import { getOrgRetrievalConfig, patchOrgRetrievalConfig } from '../../lib/org-admin-api'

export const OrgRetrievalConfigPanel = ({ orgId, readOnly }) => {
  const [payload, setPayload] = useState(null)
  const [cfg, setCfg] = useState({})
  const [baselineCfg, setBaselineCfg] = useState({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const applyPayload = useCallback((res) => {
    const values = res?.values || {}
    setPayload(res)
    setCfg(values)
    setBaselineCfg(values)
  }, [])

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getOrgRetrievalConfig(orgId)
    applyPayload(res)
  }, [orgId, applyPayload])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  const set = useCallback((key, value) => {
    setCfg((prev) => ({ ...prev, [key]: value }))
  }, [])

  const dirty = useMemo(
    () => Object.keys(buildSavePayloadDirty(cfg, baselineCfg)).length > 0,
    [cfg, baselineCfg],
  )

  const handleSave = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const updates = buildSavePayloadDirty(cfg, baselineCfg)
      const res = await patchOrgRetrievalConfig(orgId, { values: updates })
      applyPayload(res)
      setMessage('Retrieval tuning saved for this organization.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleReset = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await patchOrgRetrievalConfig(orgId, { reset_to_platform_defaults: true })
      applyPayload(res)
      setMessage('Retrieval tuning reset to platform defaults.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!orgId) return null
  if (!payload) {
    return <p className="text-sm text-slate-500">Loading retrieval tuning…</p>
  }

  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-500">
        Per-organization retrieval defaults apply to all libraries in this org on the next search.
        {payload.configured ? ' Custom overrides are active.' : ' Using platform defaults.'}
      </p>
      {error && <p className="text-xs text-red-700">{error}</p>}
      {message && <p className="text-xs text-emerald-700">{message}</p>}
      <RetrievalSettingsCard
        cfg={cfg}
        setCfg={setCfg}
        set={set}
        defaultExpanded
        hideIngestFields
      />
      {!readOnly && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy || !dirty}
            onClick={handleSave}
            className="text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md disabled:opacity-50"
          >
            Save retrieval tuning
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleReset}
            className="text-xs px-3 py-1.5 border border-slate-300 rounded-md disabled:opacity-50"
          >
            Reset to platform defaults
          </button>
        </div>
      )}
    </div>
  )
}

OrgRetrievalConfigPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgRetrievalConfigPanel.defaultProps = {
  orgId: null,
  readOnly: false,
}
