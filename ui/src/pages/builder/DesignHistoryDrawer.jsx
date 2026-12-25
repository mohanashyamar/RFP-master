import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  createLibraryDesignSnapshot,
  listLibraryDesignSnapshots,
} from '../../studio/builder-api'

export const DesignHistoryDrawer = ({
  open,
  projectId,
  busy,
  readOnly = false,
  onClose,
  onRestore,
}) => {
  const [snapshots, setSnapshots] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [snapshotName, setSnapshotName] = useState('')
  const [creating, setCreating] = useState(false)

  const refresh = useCallback(async () => {
    if (!projectId) return
    setLoading(true)
    setError('')
    try {
      const data = await listLibraryDesignSnapshots(projectId)
      setSnapshots(data.snapshots || [])
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    if (!open) return
    refresh()
  }, [open, refresh])

  const handleCreate = async () => {
    if (!projectId || !snapshotName.trim()) return
    setCreating(true)
    setError('')
    try {
      await createLibraryDesignSnapshot(projectId, snapshotName.trim())
      setSnapshotName('')
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setCreating(false)
    }
  }

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30">
      <dialog
        open
        className="w-full max-w-sm bg-white shadow-xl h-full flex flex-col m-0 max-h-none border-0 p-0"
        aria-label="Design history"
        onCancel={(event) => {
          event.preventDefault()
          onClose()
        }}
      >
        <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">Design history</h3>
          <button
            type="button"
            onClick={onClose}
            className="text-slate-500 hover:text-slate-600 text-lg leading-none"
            aria-label="Close history"
          >
            ×
          </button>
        </div>
        {readOnly ? null : (
        <div className="px-4 py-3 border-b border-slate-100 space-y-2">
          <label className="text-xs font-medium text-slate-600" htmlFor="snapshot-name">
            Save named snapshot
          </label>
          <div className="flex gap-2">
            <input
              id="snapshot-name"
              type="text"
              value={snapshotName}
              onChange={(e) => setSnapshotName(e.target.value)}
              placeholder="Before HyDE experiment"
              className="flex-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5"
              disabled={busy || creating}
            />
            <button
              type="button"
              disabled={busy || creating || !snapshotName.trim()}
              onClick={handleCreate}
              className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg disabled:opacity-50"
            >
              Save
            </button>
          </div>
        </div>
        )}
        <div className="flex-1 overflow-y-auto px-4 py-2">
          {loading && <p className="text-sm text-slate-500">Loading…</p>}
          {error && <p className="text-sm text-red-700 bg-red-50 p-2 rounded">{error}</p>}
          {!loading && snapshots.length === 0 && (
            <p className="text-sm text-slate-500">No snapshots yet. Saves also create auto snapshots.</p>
          )}
          <ul className="space-y-1">
            {snapshots.map((row) => (
              <li key={row.snapshot_id}>
                <button
                  type="button"
                  disabled={busy || readOnly}
                  onClick={() => {
                    if (!readOnly) onRestore(row.snapshot_id)
                  }}
                  className="w-full text-left px-3 py-2 rounded-lg hover:bg-slate-50 border border-transparent hover:border-slate-200 disabled:opacity-50"
                >
                  <span className="text-sm font-medium text-slate-900 block">{row.name}</span>
                  <span className="text-xs text-slate-500">
                    v{row.design_version ?? '?'}
                    {row.created_at ? ` · ${row.created_at}` : ''}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </dialog>
    </div>
  )
}

DesignHistoryDrawer.propTypes = {
  open: PropTypes.bool,
  projectId: PropTypes.string,
  busy: PropTypes.bool,
  readOnly: PropTypes.bool,
  onClose: PropTypes.func.isRequired,
  onRestore: PropTypes.func.isRequired,
}
