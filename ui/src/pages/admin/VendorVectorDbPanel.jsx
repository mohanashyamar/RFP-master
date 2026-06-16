import { useCallback, useEffect, useState } from 'react'
import {
  activateVendorVectorDb,
  DB_TYPE_LABELS,
  deactivateVendorVectorDb,
  deleteVendorVectorDb,
  listVendorVectorDbs,
  provisionVendorVectorDb,
} from '../../lib/vector-db-api'

const EMPTY_FORM = {
  db_type: 'pgvector',
  display_name: '',
  endpoint: '',
  port: '',
  api_key: '',
  connection_string: '',
  collection_name: '',
  is_default: false,
}

export const VendorVectorDbPanel = () => {
  const [instances, setInstances] = useState([])
  const [form, setForm] = useState(EMPTY_FORM)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const refresh = useCallback(async () => {
    const res = await listVendorVectorDbs()
    setInstances(res.instances || [])
  }, [])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  const handleProvision = async (event) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await provisionVendorVectorDb({
        db_type: form.db_type,
        display_name: form.display_name.trim(),
        endpoint: form.endpoint.trim() || null,
        port: form.port ? Number(form.port) : null,
        api_key: form.api_key.trim() || null,
        connection_string: form.connection_string.trim() || null,
        collection_name: form.collection_name.trim() || null,
        is_default: form.is_default,
      })
      setForm(EMPTY_FORM)
      setMessage('Vendor vector database provisioned.')
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleActivate = async (id) => {
    setBusy(true)
    setError('')
    try {
      await activateVendorVectorDb(id)
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDeactivate = async (id) => {
    setBusy(true)
    setError('')
    try {
      await deactivateVendorVectorDb(id)
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (id) => {
    setBusy(true)
    setError('')
    try {
      await deleteVendorVectorDb(id)
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Vector database catalog</h1>
        <p className="text-sm text-slate-600 mt-1">
          Provision vendor-hosted vector database instances for organizations to connect.
        </p>
      </div>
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
      <form className="border border-slate-200 rounded-xl p-4 space-y-3" onSubmit={handleProvision}>
        <h2 className="text-sm font-semibold text-slate-900">Add vendor instance</h2>
        <label className="block text-xs text-slate-600">
          <span className="block">Database type</span>
          <select
            className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
            value={form.db_type}
            disabled={busy}
            onChange={(e) => setForm((prev) => ({ ...prev, db_type: e.target.value }))}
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
            value={form.display_name}
            disabled={busy}
            onChange={(e) => setForm((prev) => ({ ...prev, display_name: e.target.value }))}
          />
        </label>
        {(form.db_type === 'chroma' || form.db_type === 'qdrant') && (
          <label className="block text-xs text-slate-600">
            <span className="block">Endpoint</span>
            <input
              type="text"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              value={form.endpoint}
              disabled={busy}
              onChange={(e) => setForm((prev) => ({ ...prev, endpoint: e.target.value }))}
            />
          </label>
        )}
        {form.db_type === 'pgvector' && (
          <label className="block text-xs text-slate-600">
            <span className="block">Connection string</span>
            <input
              type="password"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              value={form.connection_string}
              disabled={busy}
              onChange={(e) => setForm((prev) => ({ ...prev, connection_string: e.target.value }))}
            />
          </label>
        )}
        {form.db_type === 'qdrant' && (
          <label className="block text-xs text-slate-600">
            <span className="block">API key</span>
            <input
              type="password"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              value={form.api_key}
              disabled={busy}
              onChange={(e) => setForm((prev) => ({ ...prev, api_key: e.target.value }))}
            />
          </label>
        )}
        <label className="flex items-center gap-2 text-xs text-slate-600">
          <input
            type="checkbox"
            checked={form.is_default}
            disabled={busy}
            onChange={(e) => setForm((prev) => ({ ...prev, is_default: e.target.checked }))}
          />
          <span>Set as vendor default for this db type</span>
        </label>
        <button
          type="submit"
          disabled={busy}
          className="px-3 py-1.5 text-sm rounded-lg bg-indigo-600 text-white disabled:opacity-50"
        >
          Provision
        </button>
      </form>
      <div className="space-y-2">
        <h2 className="text-sm font-semibold text-slate-900">Provisioned instances</h2>
        {instances.length === 0 ? (
          <p className="text-sm text-slate-500">No vendor instances yet.</p>
        ) : (
          <ul className="text-sm space-y-2">
            {instances.map((item) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-2 border border-slate-200 rounded-lg px-3 py-2"
              >
                <span>
                  {item.display_name}{' '}
                  <span className="text-xs text-slate-500">
                    ({DB_TYPE_LABELS[item.db_type] || item.db_type}) · {item.status}
                    {item.is_default ? ' · default' : ''}
                  </span>
                </span>
                <span className="flex gap-2 text-xs">
                  {item.status !== 'active' && (
                    <button type="button" className="text-indigo-600 hover:underline" disabled={busy} onClick={() => handleActivate(item.id)}>
                      Activate
                    </button>
                  )}
                  {item.status === 'active' && (
                    <button type="button" className="text-amber-700 hover:underline" disabled={busy} onClick={() => handleDeactivate(item.id)}>
                      Deactivate
                    </button>
                  )}
                  <button type="button" className="text-red-600 hover:underline" disabled={busy} onClick={() => handleDelete(item.id)}>
                    Remove
                  </button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
