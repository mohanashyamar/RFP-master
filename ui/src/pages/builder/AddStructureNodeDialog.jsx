import PropTypes from 'prop-types'
import { useState } from 'react'

const PROJECT_ID_RE = /^[a-z0-9][a-z0-9_-]{0,63}$/

export const AddStructureNodeDialog = ({ open, nodeType, onConfirm, onClose }) => {
  const [displayName, setDisplayName] = useState('')
  const [projectId, setProjectId] = useState('')
  const [projectError, setProjectError] = useState('')

  if (!open) return null

  const isCollection = nodeType === 'collection'

  const handleSubmit = (e) => {
    e.preventDefault()
    const name = displayName.trim()
    if (!name) return
    if (isCollection) {
      const pid = projectId.trim().toLowerCase()
      if (!PROJECT_ID_RE.test(pid)) {
        setProjectError('Use lowercase letters, numbers, hyphens (2–64 chars, start with letter or digit).')
        return
      }
      onConfirm({ display_name: name, project_id: pid })
    } else {
      onConfirm({ display_name: name })
    }
    setDisplayName('')
    setProjectId('')
    setProjectError('')
  }

  const handleClose = () => {
    setDisplayName('')
    setProjectId('')
    setProjectError('')
    onClose()
  }

  return (
    <dialog
      open
      className="fixed inset-0 z-50 m-0 max-h-none max-w-none h-full w-full border-0 bg-black/40 p-4"
      aria-labelledby="add-structure-title"
      onCancel={(event) => {
        event.preventDefault()
        handleClose()
      }}
    >
      <form
        className="bg-white rounded-xl shadow-xl max-w-md w-full mx-auto p-6 space-y-4"
        onSubmit={handleSubmit}
      >
        <h3 id="add-structure-title" className="text-lg font-semibold text-slate-900">
          Add {nodeType}
        </h3>
        <label className="block text-sm font-medium text-slate-700">
          <span className="block mb-1">Display name</span>
          <input
            type="text"
            required
            autoFocus
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
          />
        </label>
        {isCollection && (
          <label className="block text-sm font-medium text-slate-700">
            <span className="block mb-1">Library ID</span>
            <input
              type="text"
              required
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value)
                setProjectError('')
              }}
              placeholder="e.g. proposals"
              className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono"
            />
            {projectError && (
              <p className="text-xs text-red-600 mt-1" role="alert">
                {projectError}
              </p>
            )}
            <p className="text-xs text-slate-500 mt-1">Folder: projects/&lt;id&gt;/</p>
          </label>
        )}
        <div className="flex gap-3 justify-end">
          <button
            type="button"
            onClick={handleClose}
            className="px-4 py-2 text-sm border border-slate-300 rounded-lg"
          >
            Cancel
          </button>
          <button
            type="submit"
            className="px-4 py-2 text-sm bg-indigo-600 text-white rounded-lg hover:bg-indigo-700"
          >
            Create
          </button>
        </div>
      </form>
    </dialog>
  )
}

AddStructureNodeDialog.propTypes = {
  open: PropTypes.bool.isRequired,
  nodeType: PropTypes.string.isRequired,
  onConfirm: PropTypes.func.isRequired,
  onClose: PropTypes.func.isRequired,
}
