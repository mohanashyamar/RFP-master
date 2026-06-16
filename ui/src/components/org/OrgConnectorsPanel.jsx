import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  createOrgConnector,
  deleteOrgConnector,
  listOrgConnectors,
  syncOrgConnector,
  testOrgConnector,
} from '../../lib/org-admin-api'

const CONNECTOR_TYPES = [
  { id: 'local_folder', label: 'Local folder' },
  { id: 's3', label: 'Amazon S3' },
]

export const OrgConnectorsPanel = ({ orgId, readOnly }) => {
  const [connectors, setConnectors] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [showCreate, setShowCreate] = useState(false)
  const [connectorType, setConnectorType] = useState('local_folder')
  const [displayName, setDisplayName] = useState('')
  const [sourcePath, setSourcePath] = useState('')
  const [s3Bucket, setS3Bucket] = useState('')
  const [s3Prefix, setS3Prefix] = useState('')
  const [accessKeyId, setAccessKeyId] = useState('')
  const [secretAccessKey, setSecretAccessKey] = useState('')

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await listOrgConnectors(orgId)
    setConnectors(res.connectors || [])
  }, [orgId])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  const handleCreate = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const config =
        connectorType === 's3'
          ? { bucket: s3Bucket.trim(), prefix: s3Prefix.trim() }
          : { source_path: sourcePath.trim() }
      const credentials =
        connectorType === 's3' && accessKeyId.trim() && secretAccessKey.trim()
          ? { access_key_id: accessKeyId.trim(), secret_access_key: secretAccessKey.trim() }
          : null
      await createOrgConnector(orgId, {
        connector_type: connectorType,
        display_name: displayName.trim() || (connectorType === 's3' ? 'S3 source' : 'Folder source'),
        config,
        credentials,
        enabled: true,
      })
      setShowCreate(false)
      setDisplayName('')
      setSourcePath('')
      setS3Bucket('')
      setS3Prefix('')
      setAccessKeyId('')
      setSecretAccessKey('')
      await refresh()
      setMessage('Connector created.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleTest = async (connectorId) => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await testOrgConnector(orgId, connectorId)
      await refresh()
      setMessage('Connection test succeeded.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSync = async (connectorId) => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await syncOrgConnector(orgId, connectorId, {})
      setMessage(`Sync staged ${res.staged_count ?? 0} file(s).`)
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (connectorId) => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await deleteOrgConnector(orgId, connectorId)
      setConnectors(res.connectors || [])
      setMessage('Connector removed.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!orgId) return null

  return (
    <div className="border border-slate-200 rounded-xl p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Data sources</h3>
      <p className="text-xs text-slate-500">
        Per-organization document connectors (local folder and S3). Sync stages files for ingest jobs.
      </p>
      {message && (
        <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
          {message}
        </p>
      )}
      {error && (
        <p className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2" role="alert">
          {error}
        </p>
      )}
      <ul className="space-y-2">
        {connectors.map((item) => (
          <li
            key={item.id}
            className="flex flex-wrap items-center justify-between gap-2 border border-slate-100 rounded-lg px-3 py-2 text-sm"
          >
            <div>
              <p className="font-medium text-slate-900">{item.display_name}</p>
              <p className="text-xs text-slate-500">
                {item.connector_type}
                {item.last_synced_at ? ` · last sync ${item.last_synced_at}` : ''}
              </p>
            </div>
            {!readOnly && (
              <div className="flex gap-2">
                <button
                  type="button"
                  className="text-xs text-indigo-600 hover:underline"
                  disabled={busy}
                  onClick={() => handleTest(item.id)}
                >
                  Test
                </button>
                <button
                  type="button"
                  className="text-xs text-indigo-600 hover:underline"
                  disabled={busy}
                  onClick={() => handleSync(item.id)}
                >
                  Sync
                </button>
                <button
                  type="button"
                  className="text-xs text-red-600 hover:underline"
                  disabled={busy}
                  onClick={() => handleDelete(item.id)}
                >
                  Remove
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {!readOnly && !showCreate && (
        <button
          type="button"
          className="text-sm text-indigo-600 hover:underline"
          onClick={() => setShowCreate(true)}
        >
          Add source
        </button>
      )}
      {!readOnly && showCreate && (
        <div className="space-y-2 border border-slate-100 rounded-lg p-3">
          <label className="block text-xs font-medium text-slate-700">
            <span className="block">Type</span>
            <select
              value={connectorType}
              onChange={(e) => setConnectorType(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
            >
              {CONNECTOR_TYPES.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-xs font-medium text-slate-700">
            <span className="block">Display name</span>
            <input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
            />
          </label>
          {connectorType === 'local_folder' ? (
            <label className="block text-xs font-medium text-slate-700">
              <span className="block">Source path</span>
              <input
                value={sourcePath}
                onChange={(e) => setSourcePath(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
                placeholder="/data/org-docs"
              />
            </label>
          ) : (
            <>
              <label className="block text-xs font-medium text-slate-700">
                <span className="block">Bucket</span>
                <input
                  value={s3Bucket}
                  onChange={(e) => setS3Bucket(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
                />
              </label>
              <label className="block text-xs font-medium text-slate-700">
                <span className="block">Prefix</span>
                <input
                  value={s3Prefix}
                  onChange={(e) => setS3Prefix(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
                />
              </label>
              <label className="block text-xs font-medium text-slate-700">
                <span className="block">Access key ID</span>
                <input
                  value={accessKeyId}
                  onChange={(e) => setAccessKeyId(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
                />
              </label>
              <label className="block text-xs font-medium text-slate-700">
                <span className="block">Secret access key</span>
                <input
                  type="password"
                  value={secretAccessKey}
                  onChange={(e) => setSecretAccessKey(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
                />
              </label>
            </>
          )}
          <div className="flex gap-2">
            <button
              type="button"
              className="text-sm bg-indigo-600 text-white rounded-md px-3 py-1.5 disabled:opacity-50"
              disabled={busy}
              onClick={handleCreate}
            >
              Save
            </button>
            <button type="button" className="text-sm text-slate-600" onClick={() => setShowCreate(false)}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

OrgConnectorsPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}
