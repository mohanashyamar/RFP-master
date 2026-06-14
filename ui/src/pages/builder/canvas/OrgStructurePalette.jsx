import PropTypes from 'prop-types'
import { canDropOnParent } from '../../studio/structure-rules-utils'

const STRUCTURE_ADD_OPTIONS = [
  { type: 'division', label: 'Division' },
  { type: 'team', label: 'Team' },
  { type: 'collection', label: 'Collection' },
]

export const OrgStructurePalette = ({
  selectedNodeId,
  nodesById,
  structureRules,
  readOnly,
  onAddChild,
}) => {
  const selected = selectedNodeId ? nodesById[selectedNodeId] : null
  const orgRoot = Object.values(nodesById || {}).find((n) => n.type === 'organization')
  const parentId = selected?.id || orgRoot?.id
  const parentType = selected?.type || orgRoot?.type || 'organization'

  const allowed = STRUCTURE_ADD_OPTIONS.filter((opt) =>
    structureRules && parentId && canDropOnParent(structureRules, opt.type, parentType),
  )

  return (
    <div className="space-y-2 p-2">
      <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Structure</p>
      {readOnly ? (
        <p className="text-xs text-slate-500">Structure is read-only.</p>
      ) : (
        <ul className="space-y-1">
          {allowed.map((opt) => (
            <li key={opt.type}>
              <button
                type="button"
                disabled={!parentId}
                onClick={() => parentId && onAddChild(parentId, opt.type)}
                className="w-full text-left text-xs px-2 py-1.5 rounded-lg text-slate-700 hover:bg-white border border-transparent hover:border-slate-200 disabled:opacity-50"
              >
                + {opt.label}
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="text-[10px] text-slate-500">
        Adds under {selected?.display_name || 'organization'}.
      </p>
    </div>
  )
}

OrgStructurePalette.propTypes = {
  selectedNodeId: PropTypes.string,
  nodesById: PropTypes.object,
  structureRules: PropTypes.object,
  readOnly: PropTypes.bool,
  onAddChild: PropTypes.func.isRequired,
}
