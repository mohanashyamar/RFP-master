import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { getOrgSecurity, patchOrgSecurity } from '../../lib/org-admin-api'

export const OrgSecurityPanel = ({ orgId, readOnly }) => {
  const [security, setSecurity] = useState(null)
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState('')
  const [panelMessage, setPanelMessage] = useState('')

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getOrgSecurity(orgId)
    setSecurity(res)
  }, [orgId])

  useEffect(() => {
    refresh().catch((e) => setPanelError(e.message))
  }, [refresh])

  const handleSave = async () => {
    if (!orgId || !security || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      const res = await patchOrgSecurity(orgId, {
        password_min_length: Number(security.password_min_length),
        password_require_numbers: Boolean(security.password_require_numbers),
        password_require_uppercase: Boolean(security.password_require_uppercase),
        password_require_special: Boolean(security.password_require_special),
        password_max_age_days: security.password_max_age_days
          ? Number(security.password_max_age_days)
          : null,
        mfa_required: Boolean(security.mfa_required),
        session_timeout_minutes: Number(security.session_timeout_minutes),
      })
      setSecurity(res)
      setPanelMessage('Security policy saved.')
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
      const res = await patchOrgSecurity(orgId, { reset_to_platform_defaults: true })
      setSecurity(res)
      setPanelMessage('Reset to platform defaults.')
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  if (!orgId) return null
  if (!security) {
    return <p className="text-sm text-slate-500">Loading security policy…</p>
  }

  return (
    <div className="border border-slate-200 rounded-xl p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Security policy</h3>
      <p className="text-xs text-slate-500">
        Password rules for members in this organization.
        {security.configured ? '' : ' Using platform defaults (min 8 characters).'}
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
        <span>Minimum password length</span>
        <input
          type="number"
          min={8}
          max={128}
          disabled={readOnly || panelBusy}
          value={security.password_min_length ?? 8}
          onChange={(e) =>
            setSecurity((prev) => ({ ...prev, password_min_length: e.target.value }))
          }
          className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm disabled:bg-slate-50"
        />
      </label>
      <div className="space-y-2">
        {[
          { key: 'password_require_numbers', label: 'Require a number' },
          { key: 'password_require_uppercase', label: 'Require uppercase letter' },
          { key: 'password_require_special', label: 'Require special character' },
          { key: 'mfa_required', label: 'Require MFA for members' },
        ].map((field) => (
          <label key={field.key} className="flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              disabled={readOnly || panelBusy}
              checked={Boolean(security[field.key])}
              onChange={(e) =>
                setSecurity((prev) => ({ ...prev, [field.key]: e.target.checked }))
              }
            />
            {field.label}
          </label>
        ))}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-xs text-slate-600 space-y-1">
          <span>Password max age (days, blank = never)</span>
          <input
            type="number"
            min={1}
            disabled={readOnly || panelBusy}
            value={security.password_max_age_days ?? ''}
            onChange={(e) =>
              setSecurity((prev) => ({
                ...prev,
                password_max_age_days: e.target.value ? Number(e.target.value) : null,
              }))
            }
            className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm disabled:bg-slate-50"
          />
        </label>
        <label className="block text-xs text-slate-600 space-y-1">
          <span>Session timeout (minutes)</span>
          <input
            type="number"
            min={5}
            disabled={readOnly || panelBusy}
            value={security.session_timeout_minutes ?? 10080}
            onChange={(e) =>
              setSecurity((prev) => ({ ...prev, session_timeout_minutes: e.target.value }))
            }
            className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm disabled:bg-slate-50"
          />
        </label>
      </div>
      {!readOnly && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={panelBusy}
            onClick={handleSave}
            className="text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md hover:bg-indigo-700 disabled:opacity-50"
          >
            Save policy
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

OrgSecurityPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgSecurityPanel.defaultProps = {
  orgId: '',
  readOnly: false,
}
