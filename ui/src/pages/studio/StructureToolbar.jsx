import PropTypes from 'prop-types'
import { addOptionsFromRules } from './structure-rules-utils'

export const StructureToolbar = ({
  selectedNode,
  structureRules,
  busy,
  onAdd,
  onDelete,
  canUndo,
  onUndo,
}) => {
  const parentType = selectedNode?.type ?? 'organization'
  const addOptions = addOptionsFromRules(structureRules)
  const allowed = addOptions.filter((o) => o.parentTypes.includes(parentType))
  const parentId = selectedNode?.id ?? null

  return (
    <div
      className="flex flex-wrap items-center gap-2 border border-slate-200 rounded-lg p-3 bg-slate-50"
      role="toolbar"
      aria-label="Structure actions"
    >
      {allowed.map((opt) => (
        <button
          key={opt.type}
          type="button"
          disabled={busy || (opt.type !== 'division' && !parentId)}
          onClick={() => onAdd(opt.type, parentId)}
          className="px-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg hover:bg-slate-100 disabled:opacity-50"
        >
          + {opt.label}
        </button>
      ))}
      {selectedNode && selectedNode.type !== 'organization' && (
        <button
          type="button"
          disabled={busy}
          onClick={onDelete}
          className="px-3 py-1.5 text-sm text-red-700 border border-red-200 rounded-lg hover:bg-red-50 disabled:opacity-50 ml-auto"
        >
          Delete
        </button>
      )}
      {canUndo && (
        <button
          type="button"
          disabled={busy}
          onClick={onUndo}
          className="px-3 py-1.5 text-sm text-slate-700 border border-slate-300 rounded-lg hover:bg-white disabled:opacity-50"
        >
          Undo
        </button>
      )}
    </div>
  )
}

const structureNodePropType = PropTypes.shape({
  id: PropTypes.string,
  type: PropTypes.string,
  display_name: PropTypes.string,
  project_id: PropTypes.string,
})

StructureToolbar.propTypes = {
  selectedNode: structureNodePropType,
  structureRules: PropTypes.object,
  busy: PropTypes.bool,
  onAdd: PropTypes.func.isRequired,
  onDelete: PropTypes.func.isRequired,
  canUndo: PropTypes.bool,
  onUndo: PropTypes.func.isRequired,
}
