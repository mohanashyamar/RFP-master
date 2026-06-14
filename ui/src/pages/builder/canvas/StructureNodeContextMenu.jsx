import PropTypes from 'prop-types'

export const StructureNodeContextMenu = ({
  open,
  x,
  y,
  node,
  readOnly,
  onClose,
  onRename,
  onAddChild,
  onOpenLibrary,
  onOpenPipeline,
  onDelete,
}) => {
  if (!open || !node) return null

  const isOrg = node.type === 'organization'
  const isCollection = node.type === 'collection' && node.project_id

  return (
    <>
      <button
        type="button"
        className="fixed inset-0 z-40 cursor-default"
        aria-label="Close context menu"
        onClick={onClose}
      />
      <div
        className="fixed z-50 min-w-[180px] rounded-lg border border-slate-200 bg-white shadow-lg py-1 text-sm"
        style={{ left: x, top: y }}
        role="menu"
      >
        {!readOnly && (
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-slate-50"
            onClick={() => {
              onRename?.(node)
              onClose()
            }}
          >
            Rename
          </button>
        )}
        {!readOnly && !isOrg && (
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-slate-50 text-red-700"
            onClick={() => {
              onDelete?.(node)
              onClose()
            }}
          >
            Delete
          </button>
        )}
        {isCollection && (
          <>
            <button
              type="button"
              className="w-full text-left px-3 py-1.5 hover:bg-slate-50"
              onClick={() => {
                onOpenLibrary?.(node.project_id)
                onClose()
              }}
            >
              Open documents
            </button>
            <button
              type="button"
              className="w-full text-left px-3 py-1.5 hover:bg-slate-50"
              onClick={() => {
                onOpenPipeline?.(node.project_id)
                onClose()
              }}
            >
              Edit pipeline
            </button>
          </>
        )}
        {!readOnly && isOrg && (
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-slate-50"
            onClick={() => {
              onAddChild?.(node.id, 'division')
              onClose()
            }}
          >
            Add division
          </button>
        )}
      </div>
    </>
  )
}

const nodePropType = PropTypes.shape({
  id: PropTypes.string,
  type: PropTypes.string,
  project_id: PropTypes.string,
  display_name: PropTypes.string,
})

StructureNodeContextMenu.propTypes = {
  open: PropTypes.bool,
  x: PropTypes.number,
  y: PropTypes.number,
  node: nodePropType,
  readOnly: PropTypes.bool,
  onClose: PropTypes.func.isRequired,
  onRename: PropTypes.func,
  onAddChild: PropTypes.func,
  onOpenLibrary: PropTypes.func,
  onOpenPipeline: PropTypes.func,
  onDelete: PropTypes.func,
}
