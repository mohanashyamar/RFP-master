import PropTypes from 'prop-types'

export const DeleteNodeDialog = ({ open, node, busy, childCount = 0, onClose, onConfirm }) => {
  if (!open || !node) return null
  const isCollection = node.type === 'collection'
  const hasChildren = childCount > 0
  const isDivision = node.type === 'division'
  const isTeam = node.type === 'team'

  return (
    <dialog
      open
      className="fixed inset-0 z-50 m-0 max-h-none max-w-none h-full w-full border-0 bg-black/40 p-4"
      aria-labelledby="delete-structure-title"
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
    >
      <div className="bg-white rounded-xl shadow-xl max-w-lg w-full mx-auto p-6 space-y-4">
        <h3 id="delete-structure-title" className="text-lg font-semibold text-slate-900">
          Remove {node.display_name}?
        </h3>
        <p className="text-sm text-slate-600">
          {hasChildren && (isDivision || isTeam)
            ? `This ${isDivision ? 'division' : 'team'} has ${childCount} child node(s). `
            : ''}
          Choose how this node and any children should be removed from the organization tree.
        </p>
        {hasChildren && (isDivision || isTeam) && (
          <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
            Policy: divisions and teams with children cannot be removed without cascade. Use
            &quot;Remove subtree&quot; below to delete the division/team and all descendants.
          </p>
        )}
        <div className="space-y-2">
          {!hasChildren && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onConfirm({ cascade: false, hardProject: false })}
              className="w-full text-left px-4 py-3 text-sm border border-slate-200 rounded-lg hover:bg-slate-50 disabled:opacity-50"
            >
              <span className="font-medium text-slate-900">Remove from tree only</span>
              <span className="block text-xs text-slate-500 mt-0.5">
                Detach node; keep library files on disk if applicable.
              </span>
            </button>
          )}
          <button
            type="button"
            disabled={busy}
            onClick={() => onConfirm({ cascade: true, hardProject: false })}
            className="w-full text-left px-4 py-3 text-sm border border-amber-200 rounded-lg hover:bg-amber-50 disabled:opacity-50"
          >
            <span className="font-medium text-amber-900">
              {hasChildren ? 'Remove subtree (cascade)' : 'Remove and archive documents'}
            </span>
            <span className="block text-xs text-amber-800 mt-0.5">
              {hasChildren
                ? 'Deletes this node and all child teams/collections (archives libraries).'
                : 'Removes child nodes; archives collection libraries.'}
            </span>
          </button>
          {isCollection && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onConfirm({ cascade: true, hardProject: true })}
              className="w-full text-left px-4 py-3 text-sm border border-red-300 rounded-lg hover:bg-red-50 disabled:opacity-50"
            >
              <span className="font-medium text-red-800">Remove and permanently delete</span>
              <span className="block text-xs text-red-700 mt-0.5">
                Deletes library files from disk. This cannot be undone.
              </span>
            </button>
          )}
        </div>
        <div className="flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-sm border border-slate-300 rounded-lg"
          >
            Cancel
          </button>
        </div>
      </div>
    </dialog>
  )
}

DeleteNodeDialog.propTypes = {
  open: PropTypes.bool.isRequired,
  childCount: PropTypes.number,
  node: PropTypes.shape({
    type: PropTypes.string,
    display_name: PropTypes.string,
  }),
  busy: PropTypes.bool,
  onClose: PropTypes.func.isRequired,
  onConfirm: PropTypes.func.isRequired,
}
