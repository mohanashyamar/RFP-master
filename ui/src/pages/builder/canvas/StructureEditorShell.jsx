import PropTypes from 'prop-types'
import { useState } from 'react'
import { StructureTree } from '../../studio/StructureTree'

const TREE_WIDTH_OPEN = 'w-64'
const TREE_WIDTH_COLLAPSED = 'w-11'

export const StructureEditorShell = ({
  tree,
  nodesById,
  selectedNodeId,
  onSelectNode,
  onMoveNode,
  structureRules,
  mutationBusy,
  readOnly = false,
  palette,
  children,
}) => {
  const [treeOpen, setTreeOpen] = useState(true)
  return (
    <div className="flex flex-1 min-h-0 h-full overflow-hidden">
      {palette && (
        <aside className="w-40 shrink-0 border-r border-slate-200 bg-slate-50 overflow-y-auto" aria-label="Structure palette">
          {palette}
        </aside>
      )}
      <aside
        className={`shrink-0 flex flex-col border-r border-slate-200 bg-white transition-[width] duration-200 ${
          treeOpen ? TREE_WIDTH_OPEN : TREE_WIDTH_COLLAPSED
        } max-sm:absolute max-sm:z-20 max-sm:h-full max-sm:shadow-lg`}
        aria-label="Structure tree sidebar"
      >
        <div className="flex items-center justify-between px-2 py-2 border-b border-slate-100 shrink-0">
          {treeOpen && (
            <span className="text-xs font-semibold text-slate-600 uppercase tracking-wide px-1">
              Structure
            </span>
          )}
          <button
            type="button"
            className="text-xs text-slate-500 hover:text-slate-800 px-1.5 py-0.5 rounded hover:bg-slate-100 ml-auto"
            aria-expanded={treeOpen}
            aria-label={treeOpen ? 'Collapse structure sidebar' : 'Expand structure sidebar'}
            onClick={() => setTreeOpen((v) => !v)}
          >
            {treeOpen ? '◂' : '▸'}
          </button>
        </div>
        {treeOpen ? (
          <div className="flex-1 min-h-0 p-2 overflow-hidden flex flex-col">
            <StructureTree
              tree={tree}
              nodesById={nodesById}
              selectedId={selectedNodeId}
              onSelect={onSelectNode}
              onMove={onMoveNode}
              structureRules={structureRules}
              busy={mutationBusy}
              readOnly={readOnly}
              panelClassName="border border-slate-200 rounded-lg p-2 overflow-y-auto bg-white flex-1 min-h-0"
            />
          </div>
        ) : (
          <button
            type="button"
            className="flex-1 flex items-center justify-center py-3 min-h-[8rem] hover:bg-slate-50"
            aria-label="Expand structure sidebar"
            onClick={() => setTreeOpen(true)}
          >
            <span
              className="text-[10px] font-semibold uppercase tracking-widest text-slate-500"
              style={{ writingMode: 'vertical-rl' }}
            >
              Structure
            </span>
          </button>
        )}
      </aside>
      <div className="flex-1 min-w-0 min-h-0 relative flex flex-col bg-slate-50">
        {children}
      </div>
    </div>
  )
}

StructureEditorShell.propTypes = {
  tree: PropTypes.array,
  nodesById: PropTypes.object,
  selectedNodeId: PropTypes.string,
  onSelectNode: PropTypes.func.isRequired,
  onMoveNode: PropTypes.func.isRequired,
  structureRules: PropTypes.object,
  mutationBusy: PropTypes.bool,
  readOnly: PropTypes.bool,
  palette: PropTypes.node,
  children: PropTypes.node,
}
