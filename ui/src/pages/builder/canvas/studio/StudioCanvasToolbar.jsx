import PropTypes from 'prop-types'
import { COPY } from '../../../../studio/copy'

export const StudioCanvasToolbar = ({
  isDirty,
  busy,
  onSave,
  onReset,
  onFitView,
  onUndo,
  onRedo,
  canUndo,
  canRedo,
  onExportPng,
  onExportSvg,
  onOpenShortcuts,
  onOpenHistory,
  resetLabel,
  showReset = true,
  saveDisabled = false,
  saveTitle,
}) => (
  <div className="flex flex-wrap items-center gap-2 shrink-0">
    {isDirty && (
      <span className="text-xs font-medium text-amber-700 bg-amber-50 border border-amber-200 rounded-full px-2 py-0.5">
        Unsaved changes
      </span>
    )}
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
    {onSave ? (
    <button
      type="button"
      disabled={busy || saveDisabled}
      onClick={onSave}
      title={saveTitle}
      className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg disabled:opacity-50"
    >
      {COPY.saveSettings}
    </button>
    ) : null}
    {showReset && onReset && (
      <button
        type="button"
        disabled={busy}
        onClick={onReset}
        className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
      >
        {resetLabel || COPY.resetToDefault}
      </button>
    )}
    {onFitView && (
      <button
        type="button"
        disabled={busy}
        onClick={onFitView}
        className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
        title="Fit canvas to view"
      >
        Fit
      </button>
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
    {onOpenHistory && (
      <button
        type="button"
        disabled={busy}
        onClick={onOpenHistory}
        className="px-2 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50 hover:bg-slate-50"
        title="Design history"
      >
        History
      </button>
    )}
  </div>
)

StudioCanvasToolbar.propTypes = {
  isDirty: PropTypes.bool,
  busy: PropTypes.bool,
  onSave: PropTypes.func,
  onReset: PropTypes.func,
  onFitView: PropTypes.func,
  onUndo: PropTypes.func,
  onRedo: PropTypes.func,
  canUndo: PropTypes.bool,
  canRedo: PropTypes.bool,
  onExportPng: PropTypes.func,
  onExportSvg: PropTypes.func,
  onOpenShortcuts: PropTypes.func,
  onOpenHistory: PropTypes.func,
  resetLabel: PropTypes.string,
  showReset: PropTypes.bool,
  saveDisabled: PropTypes.bool,
  saveTitle: PropTypes.string,
}
