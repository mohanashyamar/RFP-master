import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  deleteAdminOrgBm25,
  getAdminOrgBm25,
  patchAdminOrgBm25,
} from '../../lib/admin-org-api'

export const AdminOrgStoragePanel = ({ orgId }) => {
  const [config, setConfig] = useState(null)
  const [storageBackend, setStorageBackend] = useState('local')
  const [bucketName, setBucketName] = useState('')
  const [prefix, setPrefix] = useState('bm25/')
  const [endpointUrl, setEndpointUrl] = useState('')
  const [accessKeyId, setAccessKeyId] = useState('')
  const [secretAccessKey, setSecretAccessKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const applyConfig = useCallback((res) => {
    setConfig(res)
    setStorageBackend(res.storage_backend || 'local')
    setBucketName(res.bucket_name || '')
    setPrefix(res.prefix || 'bm25/')
    setEndpointUrl(res.endpoint_url || '')
    setAccessKeyId('')
    setSecretAccessKey('')
  }, [])

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getAdminOrgBm25(orgId)
    applyConfig(res)
  }, [orgId, applyConfig])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  const handleSave = async () => {
    if (!orgId) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const body = {
        storage_backend: storageBackend,
        bucket_name: bucketName.trim() || null,
        prefix: prefix.trim() || null,
        endpoint_url: endpointUrl.trim() || null,
      }
      if (accessKeyId.trim() && secretAccessKey.trim()) {
        body.credentials = {
          access_key_id: accessKeyId.trim(),
          secret_access_key: secretAccessKey.trim(),
        }
      }
      const res = await patchAdminOrgBm25(orgId, body)
      applyConfig(res)
      setMessage('BM25 storage settings saved.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleReset = async () => {
    if (!orgId) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await deleteAdminOrgBm25(orgId)
      applyConfig(res)
      setMessage('BM25 storage reset to platform defaults.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!orgId) return null

  return (
    <div className="border border-slate-200 rounded-lg p-3 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">BM25 object storage</h3>
      <p className="text-xs text-slate-500">
        Per-organization sparse index sidecar storage (local filesystem or S3-compatible).
        {config?.configured ? ' Custom config active.' : ' Using platform defaults.'}
      </p>
      {error && <p className="text-xs text-red-700">{error}</p>}
      {message && <p className="text-xs text-emerald-700">{message}</p>}
      <label className="block text-xs text-slate-600">
        <span className="block">Backend</span>
        <select
          value={storageBackend}
          onChange={(e) => setStorageBackend(e.target.value)}
          className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1"
        >
          <option value="local">Local filesystem</option>
          <option value="s3">S3 / MinIO</option>
        </select>
      </label>
      {storageBackend === 's3' && (
        <>
          <label className="block text-xs text-slate-600">
            <span className="block">Bucket</span>
            <input
              type="text"
              value={bucketName}
              onChange={(e) => setBucketName(e.target.value)}
              className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1"
            />
          </label>
          <label className="block text-xs text-slate-600">
            <span className="block">Prefix</span>
            <input
              type="text"
              value={prefix}
              onChange={(e) => setPrefix(e.target.value)}
              className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1"
            />
          </label>
          <label className="block text-xs text-slate-600">
            <span className="block">Endpoint URL (optional)</span>
            <input
              type="text"
              value={endpointUrl}
              onChange={(e) => setEndpointUrl(e.target.value)}
              className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1"
            />
          </label>
          <label className="block text-xs text-slate-600">
            <span className="block">Access key ID</span>
            <input
              type="text"
              value={accessKeyId}
              onChange={(e) => setAccessKeyId(e.target.value)}
              placeholder={config?.has_credentials ? 'Leave blank to keep existing' : ''}
              className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1"
            />
          </label>
          <label className="block text-xs text-slate-600">
            <span className="block">Secret access key</span>
            <input
              type="password"
              value={secretAccessKey}
              onChange={(e) => setSecretAccessKey(e.target.value)}
              className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1"
            />
          </label>
        </>
      )}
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
          onClick={handleReset}
          className="text-xs px-3 py-1.5 border border-slate-300 rounded-md disabled:opacity-50"
        >
          Reset to defaults
        </button>
      </div>
    </div>
  )
}

AdminOrgStoragePanel.propTypes = {
  orgId: PropTypes.string,
}

AdminOrgStoragePanel.defaultProps = {
  orgId: null,
}
