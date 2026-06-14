import PropTypes from 'prop-types'
import { useEffect, useRef } from 'react'

const HELP_ITEMS = [
  'Draw a connection from parent (right handle) to child (left handle) to place nodes.',
  'Drag a node onto a valid parent to reparent, or use Remove link on a selected edge.',
  'Unplaced nodes use a dashed amber border until connected under org, division, or team.',
  'Canvas positions are saved locally; hierarchy updates when you connect or remove links.',
]

export const CanvasToolbar = ({
  onZoomIn,
  onZoomOut,
  onFitView,
  onAutoLayout,
  onResetLayout,
  onExportPng,
  onExportSvg,
  onOpenShortcuts,
  selectedCount = 0,
  onBulkDelete,
  readOnly = false,
  helpOpen,
  onHelpOpenChange,
}) => {
  const helpDialogRef = useRef(null)

  useEffect(() => {
    const dialog = helpDialogRef.current
    if (!dialog) return
    if (helpOpen && !dialog.open) {
      dialog.show()
      return
    }
    if (!helpOpen && dialog.open) {
      dialog.close()
    }
  }, [helpOpen])

  const handleHelpToggle = () => {
    onHelpOpenChange(!helpOpen)
  }

  const handleHelpClose = () => {
    onHelpOpenChange(false)
  }

  return (
    <div className="absolute top-3 right-3 z-10 flex items-start gap-1.5">
      <dialog
        id="structure-canvas-help-dialog"
        ref={helpDialogRef}
        className="absolute right-0 top-full mt-1 m-0 w-72 max-w-[calc(100vw-2rem)] rounded-lg border border-slate-200 bg-white p-3 shadow-lg text-xs text-slate-700 space-y-2 open:flex open:flex-col backdrop:bg-transparent"
        aria-label="Structure canvas help"
        onClose={handleHelpClose}
      >
        <p className="font-semibold text-slate-900">Editing structure</p>
        <ul className="list-disc pl-4 space-y-1">
          {HELP_ITEMS.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </dialog>
      <div className="flex rounded-lg border border-slate-200 bg-white/95 shadow-sm backdrop-blur-sm overflow-hidden">
        <button
          type="button"
          className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 border-r border-slate-200"
          aria-label="Zoom out"
          onClick={onZoomOut}
        >
          −
        </button>
        <button
          type="button"
          className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 border-r border-slate-200"
          aria-label="Zoom in"
          onClick={onZoomIn}
        >
          +
        </button>
        {onExportPng && (
          <button
            type="button"
            className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 border-r border-slate-200"
            onClick={onExportPng}
          >
            PNG
          </button>
        )}
        {onExportSvg && (
          <button
            type="button"
            className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 border-r border-slate-200"
            onClick={onExportSvg}
          >
            SVG
          </button>
        )}
        {onOpenShortcuts && (
          <button
            type="button"
            className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 border-r border-slate-200"
            onClick={onOpenShortcuts}
            title="Keyboard shortcuts (?)"
          >
            ?
          </button>
        )}
        {!readOnly && selectedCount > 1 && onBulkDelete && (
          <button
            type="button"
            className="px-2.5 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50 border-r border-slate-200"
            onClick={onBulkDelete}
            title={`Delete ${selectedCount} selected nodes`}
          >
            Delete ({selectedCount})
          </button>
        )}
        <button
          type="button"
          className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 border-r border-slate-200"
          onClick={onFitView}
        >
          Fit view
        </button>
        <button
          type="button"
          className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 border-r border-slate-200"
          onClick={onAutoLayout}
        >
          Auto-layout
        </button>
        <button
          type="button"
          className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 border-r border-slate-200"
          onClick={onResetLayout}
          title="Restore last saved node positions from this browser"
        >
          Reset layout
        </button>
        <button
          type="button"
          className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          aria-expanded={helpOpen}
          aria-controls="structure-canvas-help-dialog"
          onClick={handleHelpToggle}
        >
          Help
        </button>
      </div>
    </div>
  )
}

CanvasToolbar.propTypes = {
  onZoomIn: PropTypes.func.isRequired,
  onZoomOut: PropTypes.func.isRequired,
  onFitView: PropTypes.func.isRequired,
  onAutoLayout: PropTypes.func.isRequired,
  onResetLayout: PropTypes.func.isRequired,
  onExportPng: PropTypes.func,
  onExportSvg: PropTypes.func,
  onOpenShortcuts: PropTypes.func,
  selectedCount: PropTypes.number,
  onBulkDelete: PropTypes.func,
  readOnly: PropTypes.bool,
  helpOpen: PropTypes.bool.isRequired,
  onHelpOpenChange: PropTypes.func.isRequired,
}
