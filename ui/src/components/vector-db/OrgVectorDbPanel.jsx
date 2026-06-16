import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  connectOrgVectorDb,
  DB_TYPE_LABELS,
  disconnectOrgVectorDb,
  listOrgVectorDbs,
  provisionOrgByodVectorDb,
  updateOrgVectorDbCredentials,
} from '../../lib/vector-db-api'

const EMPTY_BYOD = {
  db_type: 'qdrant',
  display_name: '',
  endpoint: '',
  port: '',
  api_key: '',
  connection_string: '',
  collection_name: '',
}

export const OrgVectorDbPanel = ({ orgId, readOnly, busy, onChanged }) => {
  const [connectable, setConnectable] = useState([])
  const [connected, setConnected] = useState([])
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState('')
  const [panelMessage, setPanelMessage] = useState('')
  const [mode, setMode] = useState('vendor')
  const [byodForm, setByodForm] = useState(EMPTY_BYOD)
  const [credentialDrafts, setCredentialDrafts] = useState({})

  const refreshDbs = useCallback(async () => {
    if (!orgId) return
    const res = await listOrgVectorDbs(orgId)
    setConnectable(res.connectable || [])
    setConnected(res.connected || [])
  }, [orgId])

  useEffect(() => {
    refreshDbs().catch((e) => setPanelError(e.message))
  }, [refreshDbs])

  const notifyChanged = async () => {
    await refreshDbs()
    onChanged?.()
  }

  const handleConnect = async (vendorCatalogId) => {
    if (!orgId) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      await connectOrgVectorDb(orgId, { vendor_catalog_id: vendorCatalogId })
      setPanelMessage('Vector database connected.')
      await notifyChanged()
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleDisconnect = async (catalogId) => {
    if (!orgId) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      await disconnectOrgVectorDb(orgId, catalogId)
      setPanelMessage('Vector database disconnected.')
      await notifyChanged()
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleUpdateCredentials = async (catalogId) => {
    if (!orgId) return
    const draft = credentialDrafts[catalogId] || {}
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      await updateOrgVectorDbCredentials(orgId, catalogId, {
        api_key: (draft.api_key || '').trim() || null,
        connection_string: (draft.connection_string || '').trim() || null,
        endpoint: (draft.endpoint || '').trim() || null,
        port: draft.port ? Number(draft.port) : null,
        collection_name: (draft.collection_name || '').trim() || null,
      })
      setCredentialDrafts((prev) => ({ ...prev, [catalogId]: {} }))
      setPanelMessage('Credentials updated.')
      await notifyChanged()
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleByodSubmit = async (event) => {
    event.preventDefault()
    if (!orgId) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      await provisionOrgByodVectorDb(orgId, {
        db_type: byodForm.db_type,
        display_name: byodForm.display_name.trim(),
        endpoint: byodForm.endpoint.trim() || null,
        port: byodForm.port ? Number(byodForm.port) : null,
        api_key: byodForm.api_key.trim() || null,
        connection_string: byodForm.connection_string.trim() || null,
        collection_name: byodForm.collection_name.trim() || null,
      })
      setByodForm(EMPTY_BYOD)
      setPanelMessage('Bring-your-own vector database provisioned.')
      await notifyChanged()
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  if (!orgId) return null

  const disconnected = connectable.filter((item) => !item.connected)

  return (
    <div className="border border-slate-200 rounded-xl p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Vector database credentials</h3>
      <p className="text-xs text-slate-500">
        Connect to a vendor-provisioned instance or register your own database credentials.
      </p>
      <nav className="flex gap-2" aria-label="Vector DB connection mode">
        <button
          type="button"
          className={`px-3 py-1 text-xs rounded-md ${mode === 'vendor' ? 'bg-slate-800 text-white' : 'bg-slate-100 text-slate-700'}`}
          onClick={() => setMode('vendor')}
        >
          Vendor-hosted
        </button>
        <button
          type="button"
          className={`px-3 py-1 text-xs rounded-md ${mode === 'byod' ? 'bg-slate-800 text-white' : 'bg-slate-100 text-slate-700'}`}
          onClick={() => setMode('byod')}
        >
          Bring your own
        </button>
      </nav>
      {panelMessage && (
        <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
          {panelMessage}
        </p>
      )}
      {panelError && (
        <p className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2" role="alert">
          {panelError}
        </p>
      )}
      {connected.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-medium text-slate-600">Active for this organization</p>
          <ul className="text-sm text-slate-700 space-y-2">
            {connected.map((item) => (
              <li
                key={item.id}
                className="border border-slate-100 rounded-lg px-3 py-2 space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>
                    {item.display_name}{' '}
                    <span className="text-xs text-slate-500">
                      ({DB_TYPE_LABELS[item.db_type] || item.db_type}
                      {item.hosting === 'byod' ? ' · BYOD' : ''})
                    </span>
                  </span>
                  <button
                    type="button"
                    disabled={readOnly || busy || panelBusy}
                    className="text-red-600 text-xs hover:underline disabled:opacity-50"
                    onClick={() => handleDisconnect(item.id)}
                  >
                    Disconnect
                  </button>
                </div>
                {item.hosting === 'byod' && !readOnly && (
                  <div className="space-y-2 pt-1 border-t border-slate-100">
                    {(item.db_type === 'chroma' || item.db_type === 'qdrant') && (
                      <label className="block text-xs text-slate-600">
                        <span className="block">Endpoint</span>
                        <input
                          type="text"
                          className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
                          value={credentialDrafts[item.id]?.endpoint ?? item.endpoint ?? ''}
                          disabled={busy || panelBusy}
                          onChange={(e) =>
                            setCredentialDrafts((prev) => ({
                              ...prev,
                              [item.id]: { ...prev[item.id], endpoint: e.target.value },
                            }))
                          }
                        />
                      </label>
                    )}
                    {item.db_type === 'qdrant' && (
                      <label className="block text-xs text-slate-600">
                        <span className="block">API key</span>
                        <input
                          type="password"
                          className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
                          placeholder="Leave blank to keep current"
                          disabled={busy || panelBusy}
                          onChange={(e) =>
                            setCredentialDrafts((prev) => ({
                              ...prev,
                              [item.id]: { ...prev[item.id], api_key: e.target.value },
                            }))
                          }
                        />
                      </label>
                    )}
                    {item.db_type === 'pgvector' && (
                      <label className="block text-xs text-slate-600">
                        <span className="block">Connection string</span>
                        <input
                          type="password"
                          className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
                          placeholder="Leave blank to keep current"
                          disabled={busy || panelBusy}
                          onChange={(e) =>
                            setCredentialDrafts((prev) => ({
                              ...prev,
                              [item.id]: { ...prev[item.id], connection_string: e.target.value },
                            }))
                          }
                        />
                      </label>
                    )}
                    <button
                      type="button"
                      disabled={busy || panelBusy}
                      className="text-indigo-600 text-xs hover:underline disabled:opacity-50"
                      onClick={() => handleUpdateCredentials(item.id)}
                    >
                      Update credentials
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      {mode === 'vendor' && disconnected.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-medium text-slate-600">Available vendor instances</p>
          <ul className="text-sm space-y-2">
            {disconnected.map((item) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-2 border border-slate-100 rounded-lg px-3 py-2"
              >
                <span>
                  {item.display_name}{' '}
                  <span className="text-xs text-slate-500">
                    ({DB_TYPE_LABELS[item.db_type] || item.db_type})
                  </span>
                </span>
                <button
                  type="button"
                  disabled={readOnly || busy || panelBusy}
                  className="text-indigo-600 text-xs hover:underline disabled:opacity-50"
                  onClick={() => handleConnect(item.id)}
                >
                  Connect
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {mode === 'byod' && (
        <form className="space-y-3" onSubmit={handleByodSubmit}>
          <label className="block text-xs text-slate-600">
            <span className="block">Database type</span>
            <select
              className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              value={byodForm.db_type}
              disabled={readOnly || busy || panelBusy}
              onChange={(e) => setByodForm((prev) => ({ ...prev, db_type: e.target.value }))}
            >
              <option value="pgvector">PostgreSQL (pgvector)</option>
              <option value="chroma">Chroma</option>
              <option value="qdrant">Qdrant</option>
            </select>
          </label>
          <label className="block text-xs text-slate-600">
            <span className="block">Display name</span>
            <input
              type="text"
              required
              className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              value={byodForm.display_name}
              disabled={readOnly || busy || panelBusy}
              onChange={(e) => setByodForm((prev) => ({ ...prev, display_name: e.target.value }))}
            />
          </label>
          {(byodForm.db_type === 'chroma' || byodForm.db_type === 'qdrant') && (
            <label className="block text-xs text-slate-600">
              <span className="block">Endpoint URL / host</span>
              <input
                type="text"
                className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
                value={byodForm.endpoint}
                disabled={readOnly || busy || panelBusy}
                onChange={(e) => setByodForm((prev) => ({ ...prev, endpoint: e.target.value }))}
              />
            </label>
          )}
          {byodForm.db_type === 'chroma' && (
            <label className="block text-xs text-slate-600">
              <span className="block">Port</span>
              <input
                type="number"
                className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
                value={byodForm.port}
                disabled={readOnly || busy || panelBusy}
                onChange={(e) => setByodForm((prev) => ({ ...prev, port: e.target.value }))}
              />
            </label>
          )}
          {byodForm.db_type === 'qdrant' && (
            <label className="block text-xs text-slate-600">
              <span className="block">API key</span>
              <input
                type="password"
                className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
                value={byodForm.api_key}
                disabled={readOnly || busy || panelBusy}
                onChange={(e) => setByodForm((prev) => ({ ...prev, api_key: e.target.value }))}
              />
            </label>
          )}
          {byodForm.db_type === 'pgvector' && (
            <label className="block text-xs text-slate-600">
              <span className="block">Connection string</span>
              <input
                type="password"
                className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
                value={byodForm.connection_string}
                disabled={readOnly || busy || panelBusy}
                onChange={(e) => setByodForm((prev) => ({ ...prev, connection_string: e.target.value }))}
              />
            </label>
          )}
          <label className="block text-xs text-slate-600">
            <span className="block">Collection name (optional)</span>
            <input
              type="text"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              value={byodForm.collection_name}
              disabled={readOnly || busy || panelBusy}
              onChange={(e) => setByodForm((prev) => ({ ...prev, collection_name: e.target.value }))}
            />
          </label>
          <button
            type="submit"
            disabled={readOnly || busy || panelBusy}
            className="px-3 py-1.5 text-sm rounded-lg bg-indigo-600 text-white disabled:opacity-50"
          >
            Provision BYOD
          </button>
        </form>
      )}
    </div>
  )
}

OrgVectorDbPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
  busy: PropTypes.bool,
  onChanged: PropTypes.func,
}
