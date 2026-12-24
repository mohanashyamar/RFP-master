import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  createMyMcpApiKey,
  listMyMcpApiKeys,
  revokeMyMcpApiKey,
  rotateMyMcpApiKey,
} from '../../lib/org-admin-api'
import { useAuth } from '../../context/AuthContext'

export const MyMcpKeysPanel = ({ orgId }) => {
  const { user } = useAuth()
  const readOnly = Boolean(user?.is_trial)
  const [keys, setKeys] = useState([])
  const [label, setLabel] = useState('')
  const [createdSecret, setCreatedSecret] = useState('')
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState('')
  const [panelMessage, setPanelMessage] = useState('')
  const [postgresRequired, setPostgresRequired] = useState(false)

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await listMyMcpApiKeys(orgId)
    setKeys(res.keys || [])
    setPostgresRequired(false)
  }, [orgId])

  useEffect(() => {
    refresh().catch((err) => {
      if (err?.status === 501) {
        setPostgresRequired(true)
        return
      }
      setPanelError(err.message)
    })
  }, [refresh])

  const handleCreate = async () => {
    if (!orgId) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    setCreatedSecret('')
    try {
      const res = await createMyMcpApiKey(orgId, { label: label.trim() || undefined })
      setCreatedSecret(res.key_secret)
      setLabel('')
      setPanelMessage('Personal MCP key created. Copy the secret into your editor config now.')
      await refresh()
    } catch (err) {
      setPanelError(err.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleRevoke = async (keyId) => {
    if (!orgId) return
    setPanelBusy(true)
    setPanelError('')
    try {
      await revokeMyMcpApiKey(orgId, keyId)
      setPanelMessage('Personal MCP key revoked.')
      await refresh()
    } catch (err) {
      setPanelError(err.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleRotate = async (keyId) => {
    if (!orgId) return
    setPanelBusy(true)
    setPanelError('')
    setCreatedSecret('')
    try {
      const res = await rotateMyMcpApiKey(orgId, keyId)
      setCreatedSecret(res.key_secret)
      setPanelMessage('Key rotated. Copy the new secret now.')
      await refresh()
    } catch (err) {
      setPanelError(err.message)
    } finally {
      setPanelBusy(false)
    }
  }

  if (!orgId) return null

  if (postgresRequired) {
    return (
      <div className="border border-slate-200 rounded-xl p-4">
        <h3 className="text-sm font-semibold text-slate-900">My MCP keys</h3>
        <p className="text-xs text-slate-500 mt-2">
          Personal MCP keys require Postgres-backed identity storage (PROJECT_STORE=postgres).
        </p>
      </div>
    )
  }

  return (
    <div className="border border-slate-200 rounded-xl p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">My MCP keys</h3>
      <p className="text-xs text-slate-500">
        {readOnly
          ? 'Demo sessions can review connection details. Creating a personal MCP key needs a full account.'
          : 'Create a personal API key for MCP clients (Cursor, Claude Desktop). Keys are scoped to you and this organization only.'}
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
      {createdSecret && (
        <div className="text-xs bg-slate-900 text-slate-100 rounded-lg px-3 py-2 font-mono break-all">
          {createdSecret}
        </div>
      )}
      {readOnly ? null : (
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex-1 min-w-40">
            <span className="block text-xs font-medium text-slate-600">Label (optional)</span>
            <input
              type="text"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              className="mt-1 w-full border border-slate-300 rounded-md px-2 py-1 text-sm"
              aria-label="MCP key label"
            />
          </label>
          <button
            type="button"
            disabled={panelBusy}
            onClick={handleCreate}
            className="text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md hover:bg-indigo-700 disabled:opacity-50"
          >
            {panelBusy ? 'Working…' : 'Create key'}
          </button>
        </div>
      )}
      <ul className="divide-y divide-slate-100 border border-slate-200 rounded-lg">
        {keys.length === 0 ? (
          <li className="py-2 px-3 text-xs text-slate-500">No personal MCP keys yet.</li>
        ) : (
          keys.map((key) => (
            <li key={key.id} className="flex flex-wrap items-center gap-2 px-3 py-2 text-xs">
              <span className="flex-1 font-medium text-slate-800">{key.label || `Key ${key.id}`}</span>
              <span className="text-slate-500">{key.revoked_at ? 'Revoked' : 'Active'}</span>
              {!readOnly && !key.revoked_at && (
                <>
                  <button
                    type="button"
                    disabled={panelBusy}
                    onClick={() => handleRotate(key.id)}
                    className="text-indigo-700 hover:underline"
                  >
                    Rotate
                  </button>
                  <button
                    type="button"
                    disabled={panelBusy}
                    onClick={() => handleRevoke(key.id)}
                    className="text-red-700 hover:underline"
                  >
                    Revoke
                  </button>
                </>
              )}
            </li>
          ))
        )}
      </ul>
    </div>
  )
}

MyMcpKeysPanel.propTypes = {
  orgId: PropTypes.string,
}
