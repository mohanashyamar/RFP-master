import PropTypes from 'prop-types'

export const OrgStructureToolbar = ({
  busy,
  readOnly,
  selectedCount,
  canUndo,
  canRedo,
  onUndo,
  onRedo,
  onZoomIn,
  onZoomOut,
  onFitView,
  onAutoLayout,
  onResetLayout,
  onExportPng,
  onExportSvg,
  onOpenShortcuts,
  onBulkDelete,
  onOpenHelp,
}) => (
  <div className="flex flex-wrap items-center gap-2 shrink-0">
    {onUndo && (
      <button
        type="button"
        disabled={busy || !canUndo}
        onClick={onUndo}
        className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
        title="Undo (Ctrl+Z)"
      >
        Undo
      </button>
    )}
    {onRedo && (
      <button
        type="button"
        disabled={busy || !canRedo}
        onClick={onRedo}
        className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
        title="Redo (Ctrl+Y)"
      >
        Redo
      </button>
    )}
    <button
      type="button"
      disabled={busy}
      onClick={onZoomOut}
      className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
      aria-label="Zoom out"
    >
      −
    </button>
    <button
      type="button"
      disabled={busy}
      onClick={onZoomIn}
      className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
      aria-label="Zoom in"
    >
      +
    </button>
    <button
      type="button"
      disabled={busy}
      onClick={onFitView}
      className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
      title="Fit canvas to view"
    >
      Fit
    </button>
    {!readOnly && (
      <>
        <button
          type="button"
          disabled={busy}
          onClick={onAutoLayout}
          className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
        >
          Auto-layout
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={onResetLayout}
          className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
          title="Restore last saved node positions from this browser"
        >
          Reset layout
        </button>
      </>
    )}
    {onExportPng && (
      <button
        type="button"
        disabled={busy}
        onClick={onExportPng}
        className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
        title="Export canvas PNG"
      >
        PNG
      </button>
    )}
    {onExportSvg && (
      <button
        type="button"
        disabled={busy}
        onClick={onExportSvg}
        className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
        title="Export canvas SVG"
      >
        SVG
      </button>
    )}
    {onOpenShortcuts && (
      <button
        type="button"
        disabled={busy}
        onClick={onOpenShortcuts}
        className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
        title="Keyboard shortcuts (?)"
      >
        ?
      </button>
    )}
    {onOpenHelp && (
      <button
        type="button"
        disabled={busy}
        onClick={onOpenHelp}
        className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
      >
        Help
      </button>
    )}
    {!readOnly && selectedCount > 1 && onBulkDelete && (
      <button
        type="button"
        disabled={busy}
        onClick={onBulkDelete}
        className="px-2 py-1.5 text-sm border border-red-200 text-red-700 rounded-lg hover:bg-red-50"
        title={`Delete ${selectedCount} selected nodes`}
      >
        Delete ({selectedCount})
      </button>
    )}
  </div>
)

OrgStructureToolbar.propTypes = {
  busy: PropTypes.bool,
  readOnly: PropTypes.bool,
  selectedCount: PropTypes.number,
  canUndo: PropTypes.bool,
  canRedo: PropTypes.bool,
  onUndo: PropTypes.func,
  onRedo: PropTypes.func,
  onZoomIn: PropTypes.func.isRequired,
  onZoomOut: PropTypes.func.isRequired,
  onFitView: PropTypes.func.isRequired,
  onAutoLayout: PropTypes.func.isRequired,
  onResetLayout: PropTypes.func.isRequired,
  onExportPng: PropTypes.func,
  onExportSvg: PropTypes.func,
  onOpenShortcuts: PropTypes.func,
  onBulkDelete: PropTypes.func,
  onOpenHelp: PropTypes.func,
}
