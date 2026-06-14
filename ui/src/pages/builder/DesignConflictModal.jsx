import PropTypes from 'prop-types'

export function DesignConflictModal({
  open,
  storedVersion,
  expectedVersion,
  onReload,
  onOverwrite,
  onCancel,
  busy = false,
}) {
  if (!open) return null

  return (
    <dialog
      open
      className="fixed inset-0 z-50 m-0 flex h-full max-h-none w-full max-w-none items-center justify-center border-0 bg-black/40 p-4"
      aria-labelledby="design-conflict-title"
    >
      <div className="bg-white rounded-xl shadow-lg max-w-md w-full p-5 space-y-4">
        <h3 id="design-conflict-title" className="text-lg font-semibold text-slate-900">
          Design changed elsewhere
        </h3>
        <p className="text-sm text-slate-600">
          Another save updated this design while you were editing (server version{' '}
          <span className="font-medium">{storedVersion}</span>, your copy{' '}
          <span className="font-medium">{expectedVersion}</span>). Reload to pick up the latest
          settings, or overwrite with your canvas changes.
        </p>
        <div className="flex flex-wrap gap-2 justify-end">
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg hover:bg-slate-50 disabled:opacity-50"
          >
            Keep editing
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onReload}
            className="px-3 py-1.5 text-sm border border-indigo-300 text-indigo-700 rounded-lg hover:bg-indigo-50 disabled:opacity-50"
          >
            Reload server version
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onOverwrite}
            className="px-3 py-1.5 text-sm bg-amber-600 text-white rounded-lg hover:bg-amber-700 disabled:opacity-50"
          >
            Overwrite server
          </button>
        </div>
      </div>
    </dialog>
  )
}

DesignConflictModal.propTypes = {
  open: PropTypes.bool,
  storedVersion: PropTypes.number,
  expectedVersion: PropTypes.number,
  onReload: PropTypes.func.isRequired,
  onOverwrite: PropTypes.func.isRequired,
  onCancel: PropTypes.func.isRequired,
  busy: PropTypes.bool,
}
