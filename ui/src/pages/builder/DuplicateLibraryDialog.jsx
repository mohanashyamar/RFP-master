import PropTypes from 'prop-types'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Button } from '../../components/ui/button'
import { slugFromLabel, validateTemplateId } from '../../lib/template-form'
import { duplicateProject } from '../../studio/api'

const defaultNewId = (sourceId, displayName) => {
  const base = slugFromLabel(`${displayName || sourceId} copy`)
  if (base !== sourceId) return base
  return `${sourceId}-copy`.slice(0, 64)
}

export const DuplicateLibraryDialog = ({
  open,
  sourceProjectId,
  sourceDisplayName,
  onClose,
  onSuccess,
}) => {
  const [newProjectId, setNewProjectId] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [idError, setIdError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!open || !sourceProjectId) return
    setNewProjectId(defaultNewId(sourceProjectId, sourceDisplayName))
    setDisplayName(`${sourceDisplayName || sourceProjectId} (copy)`)
    setIdError('')
  }, [open, sourceProjectId, sourceDisplayName])

  if (!open || !sourceProjectId) return null

  const handleSubmit = async (e) => {
    e.preventDefault()
    const pid = newProjectId.trim().toLowerCase()
    const idErr = validateTemplateId(pid)
    if (idErr) {
      setIdError(idErr)
      return
    }
    setBusy(true)
    try {
      await duplicateProject(sourceProjectId, {
        new_project_id: pid,
        display_name: displayName.trim() || undefined,
      })
      toast.success(`Library duplicated as ${pid}`)
      onSuccess(pid)
      onClose()
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog
      open
      className="fixed inset-0 z-50 m-0 max-h-none max-w-none h-full w-full border-0 bg-black/40 p-4"
      aria-labelledby="duplicate-library-title"
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
    >
      <form
        className="bg-white rounded-xl shadow-xl max-w-md w-full mx-auto p-6 space-y-4"
        onSubmit={handleSubmit}
      >
        <h3 id="duplicate-library-title" className="text-lg font-semibold text-slate-900">
          Duplicate library
        </h3>
        <p className="text-sm text-slate-600">
          Copies manifest and folder layout from{' '}
          <strong>{sourceDisplayName || sourceProjectId}</strong>. Vector index is not copied — re-index
          after duplicate. A new collection node is added under the same team in the organization tree.
        </p>
        <label className="block text-sm font-medium text-slate-700">
          <span className="block mb-1">New library ID</span>
          <input
            type="text"
            required
            value={newProjectId}
            onChange={(e) => {
              setNewProjectId(e.target.value)
              setIdError('')
            }}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono"
          />
          {idError && (
            <p className="text-xs text-red-600 mt-1" role="alert">
              {idError}
            </p>
          )}
        </label>
        <label className="block text-sm font-medium text-slate-700">
          <span className="block mb-1">Display name</span>
          <input
            type="text"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
          />
        </label>
        <div className="flex gap-3 justify-end">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="px-4 py-2 text-sm border border-slate-300 rounded-lg"
          >
            Cancel
          </button>
          <Button type="submit" disabled={busy}>
            {busy ? 'Duplicating…' : 'Duplicate'}
          </Button>
        </div>
      </form>
    </dialog>
  )
}

DuplicateLibraryDialog.propTypes = {
  open: PropTypes.bool.isRequired,
  sourceProjectId: PropTypes.string,
  sourceDisplayName: PropTypes.string,
  onClose: PropTypes.func.isRequired,
  onSuccess: PropTypes.func.isRequired,
}
