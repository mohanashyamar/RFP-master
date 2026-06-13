import PropTypes from 'prop-types'
import { useMemo, useState } from 'react'
import {
  DndContext,
  DragOverlay,
  PointerSensor,
  useSensor,
  useSensors,
  closestCenter,
} from '@dnd-kit/core'
import {
  SortableContext,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'

import { canDropOnParent } from './structure-rules-utils'

const TYPE_ICONS = {
  organization: '🏢',
  division: '📁',
  team: '👥',
  collection: '📚',
}

const flattenTree = (tree, depth = 0, parentId = null) => {
  const rows = []
  ;(tree || []).forEach((node, index, siblings) => {
    rows.push({
      id: node.id,
      type: node.type,
      display_name: node.display_name,
      project_id: node.project_id,
      depth,
      parentId,
      sortIndex: index,
      ariaLevel: depth + 1,
      ariaSetSize: siblings.length,
      ariaPosInSet: index + 1,
    })
    if (node.children?.length) {
      rows.push(...flattenTree(node.children, depth + 1, node.id))
    }
  })
  return rows
}

const SortableRow = ({
  row,
  selectedId,
  onSelect,
  dropTargetId,
  readOnly = false,
}) => {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: row.id,
  })
  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.4 : 1,
    paddingLeft: `${row.depth * 12}px`,
  }
  const isSelected = selectedId === row.id
  const isDropTarget = dropTargetId === row.id
  return (
    <div
      ref={setNodeRef}
      style={style}
      className={`flex items-center gap-2 py-1.5 px-2 rounded-lg cursor-pointer ${
        isSelected ? 'bg-indigo-100 ring-1 ring-indigo-300' : 'hover:bg-slate-100'
      } ${isDropTarget ? 'ring-2 ring-emerald-400 bg-emerald-50' : ''}`}
      role="treeitem"
      aria-selected={isSelected}
      aria-level={row.ariaLevel}
      aria-setsize={row.ariaSetSize}
      aria-posinset={row.ariaPosInSet}
      tabIndex={0}
      onClick={() => onSelect(row.id)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          onSelect(row.id)
        }
      }}
    >
      {!readOnly && (
        <button
          type="button"
          className="text-slate-400 hover:text-slate-600 cursor-grab active:cursor-grabbing px-1"
          aria-label={`Drag ${row.display_name}`}
          {...attributes}
          {...listeners}
          onClick={(e) => e.stopPropagation()}
          onKeyDown={(e) => e.stopPropagation()}
        >
          ⠿
        </button>
      )}
      <span className="text-sm shrink-0" aria-hidden>
        {TYPE_ICONS[row.type] || '•'}
      </span>
      <span className="text-sm text-slate-900 truncate flex-1 min-w-0">
        {row.display_name}
      </span>
      {row.type === 'collection' && row.project_id && (
        <span className="text-xs text-slate-400 ml-auto truncate max-w-[8rem]">
          {row.project_id}
        </span>
      )}
    </div>
  )
}

export const StructureTree = ({
  tree,
  nodesById,
  selectedId,
  onSelect,
  onMove,
  structureRules,
  busy,
  readOnly = false,
  panelClassName,
}) => {
  const rows = useMemo(() => flattenTree(tree), [tree])
  const [activeId, setActiveId] = useState(null)
  const [dropTargetId, setDropTargetId] = useState(null)
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
  )
  const activeRow = rows.find((r) => r.id === activeId)

  const handleDragEnd = async (event) => {
    const { active, over } = event
    setActiveId(null)
    setDropTargetId(null)
    if (readOnly || !over || active.id === over.id || busy) return
    const dragged = nodesById[active.id]
    const target = nodesById[over.id]
    if (!dragged || !target) return
    if (dragged.type === 'organization') return
    if (canDropOnParent(structureRules, dragged.type, target.type)) {
      await onMove(dragged.id, { parent_id: target.id, sort_order: 0 })
      return
    }
    if (dragged.parent_id === target.parent_id) {
      await onMove(dragged.id, {
        parent_id: dragged.parent_id,
        sort_order: target.sort_order ?? 0,
      })
    }
  }

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={closestCenter}
      onDragStart={({ active }) => setActiveId(active.id)}
      onDragOver={({ over }) => setDropTargetId(over?.id ?? null)}
      onDragEnd={handleDragEnd}
      onDragCancel={() => {
        setActiveId(null)
        setDropTargetId(null)
      }}
    >
      <div
        className={panelClassName || 'border border-slate-200 rounded-lg p-2 max-h-[28rem] overflow-y-auto bg-white'}
        role="tree"
      >
        <SortableContext items={rows.map((r) => r.id)} strategy={verticalListSortingStrategy}>
          {rows.map((row) => (
            <SortableRow
              key={row.id}
              row={row}
              selectedId={selectedId}
              onSelect={onSelect}
              dropTargetId={dropTargetId}
              readOnly={readOnly}
            />
          ))}
        </SortableContext>
        {rows.length === 0 && (
          <p className="text-sm text-slate-500 p-4 text-center">No structure yet. Add a division to get started.</p>
        )}
      </div>
      <DragOverlay>
        {activeRow ? (
          <div className="bg-white border border-indigo-300 shadow-lg rounded-lg px-3 py-2 text-sm">
            {activeRow.display_name}
          </div>
        ) : null}
      </DragOverlay>
    </DndContext>
  )
}

const structureRowPropType = PropTypes.shape({
  id: PropTypes.string.isRequired,
  type: PropTypes.string,
  display_name: PropTypes.string,
  project_id: PropTypes.string,
  depth: PropTypes.number,
  parentId: PropTypes.string,
  sortIndex: PropTypes.number,
  ariaLevel: PropTypes.number,
  ariaSetSize: PropTypes.number,
  ariaPosInSet: PropTypes.number,
})

const structureNodePropType = PropTypes.shape({
  id: PropTypes.string,
  type: PropTypes.string,
  display_name: PropTypes.string,
  project_id: PropTypes.string,
  parent_id: PropTypes.string,
  sort_order: PropTypes.number,
})

SortableRow.propTypes = {
  row: structureRowPropType.isRequired,
  selectedId: PropTypes.string,
  onSelect: PropTypes.func.isRequired,
  dropTargetId: PropTypes.string,
  readOnly: PropTypes.bool,
}

StructureTree.propTypes = {
  tree: PropTypes.array,
  nodesById: PropTypes.objectOf(structureNodePropType),
  selectedId: PropTypes.string,
  onSelect: PropTypes.func.isRequired,
  onMove: PropTypes.func.isRequired,
  structureRules: PropTypes.object,
  busy: PropTypes.bool,
  readOnly: PropTypes.bool,
  panelClassName: PropTypes.string,
}
