import PropTypes from 'prop-types'

export const CanvasShortcutsDialog = ({ open, title, shortcuts, onClose }) => {
  if (!open) return null

  return (
    <dialog
      open
      className="fixed inset-0 z-50 m-0 max-h-none max-w-none h-full w-full border-0 bg-black/40 p-4 flex items-center justify-center"
      aria-labelledby="canvas-shortcuts-title"
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
    >
      <div className="bg-white rounded-xl shadow-lg max-w-md w-full p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h3 id="canvas-shortcuts-title" className="text-lg font-semibold text-slate-900">
            {title}
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="text-slate-500 hover:text-slate-600 text-lg leading-none"
            aria-label="Close shortcuts"
          >
            ×
          </button>
        </div>
        <table className="w-full text-sm">
          <tbody>
            {shortcuts.map((row) => (
              <tr key={row.keys} className="border-b border-slate-100 last:border-0">
                <td className="py-2 pr-4 font-mono text-xs text-indigo-700 whitespace-nowrap">
                  {row.keys}
                </td>
                <td className="py-2 text-slate-600">{row.label}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="text-xs text-slate-500">Press ? to toggle this panel when focused on the canvas.</p>
      </div>
    </dialog>
  )
}

CanvasShortcutsDialog.propTypes = {
  open: PropTypes.bool,
  title: PropTypes.string,
  shortcuts: PropTypes.arrayOf(
    PropTypes.shape({
      keys: PropTypes.string,
      label: PropTypes.string,
    }),
  ),
  onClose: PropTypes.func.isRequired,
}
