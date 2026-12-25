import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  getOrgAuditRetention,
  patchOrgAuditRetention,
  purgeOrgAuditRetention,
} from '../../lib/org-admin-api'

export const OrgAuditRetentionPanel = ({ orgId, readOnly }) => {
  const [config, setConfig] = useState(null)
  const [days, setDays] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const applyConfig = useCallback((res) => {
    setConfig(res)
    setDays(
      res.uses_platform_default ? '' : String(res.audit_retention_days ?? ''),
    )
  }, [])

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getOrgAuditRetention(orgId)
    applyConfig(res)
  }, [orgId, applyConfig])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  const handleSave = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const body = {
        audit_retention_days: days.trim() ? Number(days) : null,
      }
      const res = await patchOrgAuditRetention(orgId, body)
      applyConfig(res)
      setMessage('Audit retention updated.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handlePurge = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await purgeOrgAuditRetention(orgId)
      setMessage(`Purged ${res.deleted_rows} expired audit rows.`)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!orgId) return null

  return (
    <div className="border border-slate-200 rounded-lg p-3 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Audit log retention</h3>
      <p className="text-xs text-slate-500">
        Platform default: {config?.platform_default_days ?? '—'} days.
        {!config
          ? ''
          : config.uses_platform_default
            ? ' This organization uses the platform default.'
            : ` Active retention: ${config.audit_retention_days ?? '—'} days.`}
      </p>
      {error && <p className="text-xs text-red-700">{error}</p>}
      {message && <p className="text-xs text-emerald-700">{message}</p>}
      <label className="block text-xs text-slate-600">
        <span className="block">Retention days (blank = platform default)</span>
        <input
          type="number"
          min={1}
          value={days}
          disabled={readOnly}
          onChange={(e) => setDays(e.target.value)}
          className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1 disabled:opacity-50"
        />
      </label>
      {!readOnly && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={handleSave}
            className="text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md disabled:opacity-50"
          >
            Save
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handlePurge}
            className="text-xs px-3 py-1.5 border border-slate-300 rounded-md disabled:opacity-50"
          >
            Purge expired rows now
          </button>
        </div>
      )}
    </div>
  )
}

OrgAuditRetentionPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgAuditRetentionPanel.defaultProps = {
  orgId: null,
  readOnly: false,
}
