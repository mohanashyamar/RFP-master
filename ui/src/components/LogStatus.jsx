import { useCallback, useEffect, useState } from 'react'

const fetchStatus = () =>
  fetch('/api/logs/status').then((response) => {
    if (!response.ok) throw new Error(`Log status failed (${response.status})`)
    return response.json()
  })

export default function LogStatus() {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')
  const [rotating, setRotating] = useState(false)

  const load = useCallback(() => {
    setError('')
    fetchStatus()
      .then(setStatus)
      .catch((err) => setError(err.message))
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const handleRotate = () => {
    setRotating(true)
    fetch('/api/logs/rotate', { method: 'POST' })
      .then(() => load())
      .catch((err) => setError(err.message))
      .finally(() => setRotating(false))
  }

  if (error) {
    return <p className="text-xs text-red-600">{error}</p>
  }
  if (!status) {
    return <span className="text-xs text-slate-500">Loading log status…</span>
  }

  const app = status.files?.app
  const audit = status.files?.audit

  return (
    <div className="text-xs text-slate-600 space-y-2 border border-slate-200 rounded-lg p-3 bg-slate-50">
      <p className="font-medium text-slate-700">Application logs</p>
      <p>app.log — {app?.size_human ?? (app?.exists === false ? 'not found' : '—')}</p>
      <p>audit.jsonl — {audit?.size_human ?? (audit?.exists === false ? 'not found' : '—')}</p>
      <p>{status.subscribers ?? 0} live subscriber(s) · buffer {status.buffer_count ?? 0}</p>
      <button
        type="button"
        onClick={handleRotate}
        disabled={rotating}
        className="mt-1 px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 text-slate-100 disabled:opacity-50"
      >
        {rotating ? 'Rotating…' : 'Rotate logs now'}
      </button>
    </div>
  )
}
