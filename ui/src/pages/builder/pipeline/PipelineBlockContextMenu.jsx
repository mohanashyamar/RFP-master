import PropTypes from 'prop-types'

export const PipelineBlockContextMenu = ({
  open,
  x,
  y,
  blockId,
  label,
  onClose,
  onFocusInspector,
  onFitView,
  onRemove,
}) => {
  if (!open || !blockId) return null

  return (
    <>
      <button
        type="button"
        className="fixed inset-0 z-40 cursor-default"
        aria-label="Close context menu"
        onClick={onClose}
      />
      <div
        className="fixed z-50 min-w-[160px] rounded-lg border border-slate-200 bg-white shadow-lg py-1 text-sm"
        style={{ left: x, top: y }}
        role="menu"
      >
        <p className="px-3 py-1 text-xs text-slate-500 truncate">{label || blockId}</p>
        <button
          type="button"
          className="w-full text-left px-3 py-1.5 hover:bg-slate-50"
          onClick={() => {
            onFocusInspector?.(blockId)
            onClose()
          }}
        >
          Open inspector
        </button>
        <button
          type="button"
          className="w-full text-left px-3 py-1.5 hover:bg-slate-50"
          onClick={() => {
            onFitView?.(blockId)
            onClose()
          }}
        >
          Fit to block
        </button>
        {onRemove && (
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-slate-50 text-red-700"
            onClick={() => {
              onRemove(blockId)
              onClose()
            }}
          >
            Remove from canvas
          </button>
        )}
      </div>
    </>
  )
}

PipelineBlockContextMenu.propTypes = {
  open: PropTypes.bool,
  x: PropTypes.number,
  y: PropTypes.number,
  blockId: PropTypes.string,
  label: PropTypes.string,
  onClose: PropTypes.func.isRequired,
  onFocusInspector: PropTypes.func,
  onFitView: PropTypes.func,
  onRemove: PropTypes.func,
}
