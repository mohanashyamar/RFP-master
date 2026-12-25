import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  createOrgApiKey,
  listOrgApiKeys,
  revokeOrgApiKey,
  rotateOrgApiKey,
} from '../../lib/org-admin-api'

export const OrgApiKeysPanel = ({ orgId, readOnly }) => {
  const [keys, setKeys] = useState([])
  const [label, setLabel] = useState('')
  const [role, setRole] = useState('member')
  const [createdSecret, setCreatedSecret] = useState('')
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState('')
  const [panelMessage, setPanelMessage] = useState('')

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await listOrgApiKeys(orgId)
    setKeys(res.keys || [])
  }, [orgId])

  useEffect(() => {
    refresh().catch((e) => setPanelError(e.message))
  }, [refresh])

  const handleCreate = async () => {
    if (!orgId || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    setCreatedSecret('')
    try {
      const res = await createOrgApiKey(orgId, {
        label: label.trim() || undefined,
        role,
      })
      setCreatedSecret(res.key_secret)
      setLabel('')
      setPanelMessage('API key created. Copy the secret now — it will not be shown again.')
      await refresh()
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleRevoke = async (keyId) => {
    if (!orgId || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    try {
      await revokeOrgApiKey(orgId, keyId)
      setPanelMessage('API key revoked.')
      await refresh()
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleRotate = async (keyId) => {
    if (!orgId || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    setCreatedSecret('')
    try {
      const res = await rotateOrgApiKey(orgId, keyId)
      setCreatedSecret(res.key_secret)
      setPanelMessage('API key rotated. Copy the new secret now.')
      await refresh()
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  if (!orgId) return null

  return (
    <div className="border border-slate-200 rounded-xl p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">API keys</h3>
      <p className="text-xs text-slate-500">
        Create keys scoped to this organization. Secrets are shown once on create or rotate.
      </p>
      {panelMessage && (
        <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
          {panelMessage}
        </p>
      )}
      {createdSecret && (
        <div className="text-xs bg-slate-900 text-slate-100 rounded-lg px-3 py-2 font-mono break-all">
          {createdSecret}
        </div>
      )}
      {panelError && (
        <p className="text-xs text-red-800 bg-red-50 border border-red-200 rounded-lg px-3 py-2" role="alert">
          {panelError}
        </p>
      )}
      {!readOnly && (
        <div className="flex flex-wrap gap-2 items-end">
          <label className="text-xs text-slate-600">
            <span className="block">Label</span>
            <input
              type="text"
              value={label}
              disabled={panelBusy}
              onChange={(e) => setLabel(e.target.value)}
              className="mt-1 block rounded-md border border-slate-300 px-2 py-1.5 text-sm"
              placeholder="e.g. CI pipeline"
            />
          </label>
          <label className="text-xs text-slate-600">
            <span className="block">Role</span>
            <select
              value={role}
              disabled={panelBusy}
              onChange={(e) => setRole(e.target.value)}
              className="mt-1 block rounded-md border border-slate-300 px-2 py-1.5 text-sm"
            >
              <option value="member">Member (read/write)</option>
              <option value="readonly">Read-only</option>
            </select>
          </label>
          <button
            type="button"
            disabled={panelBusy}
            onClick={handleCreate}
            className="text-xs px-3 py-1.5 rounded-md bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            Create key
          </button>
        </div>
      )}
      <ul className="divide-y divide-slate-100 text-sm">
        {keys.filter((k) => !k.revoked_at).map((key) => (
          <li key={key.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="font-medium text-slate-800">{key.label || `Key #${key.id}`}</span>
              <span className="text-xs text-slate-500 ml-2">{key.role}</span>
              {key.last_used_at && (
                <span className="text-xs text-slate-500 block">Last used {key.last_used_at}</span>
              )}
            </div>
            {!readOnly && (
              <span className="flex gap-2">
                <button
                  type="button"
                  disabled={panelBusy}
                  onClick={() => handleRotate(key.id)}
                  className="text-xs text-indigo-600 hover:underline disabled:opacity-50"
                >
                  Rotate
                </button>
                <button
                  type="button"
                  disabled={panelBusy}
                  onClick={() => handleRevoke(key.id)}
                  className="text-xs text-red-600 hover:underline disabled:opacity-50"
                >
                  Revoke
                </button>
              </span>
            )}
          </li>
        ))}
        {keys.filter((k) => !k.revoked_at).length === 0 && (
          <li className="py-2 text-xs text-slate-500">No active API keys for this organization.</li>
        )}
      </ul>
    </div>
  )
}

OrgApiKeysPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}
