import PropTypes from 'prop-types'
import { BaseEdge, EdgeLabelRenderer, getSmoothStepPath, useReactFlow } from '@xyflow/react'

const HANDLE_RADIUS = 6

export function HierarchyEdge({
  id,
  target,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  markerEnd,
  selected,
}) {
  const { getNodes } = useReactFlow()
  const [edgePath, labelX, labelY] = getSmoothStepPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
    borderRadius: 8,
  })

  const handleDelete = (event) => {
    event.stopPropagation()
    const orgNode = getNodes().find((n) => n.type === 'organization')
    const childNode = getNodes().find((n) => n.id === target)
    if (!orgNode || !childNode || childNode.type === 'organization') return
    childNode.data?.callbacks?.onReparent?.(target, orgNode.id)
  }

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={{
          stroke: selected ? '#6366f1' : '#94a3b8',
          strokeWidth: selected ? 2 : 1.5,
        }}
      />
      <circle
        cx={sourceX}
        cy={sourceY}
        r={HANDLE_RADIUS}
        className="fill-indigo-500 stroke-white stroke-2 pointer-events-none"
        aria-hidden
      />
      <circle
        cx={targetX}
        cy={targetY}
        r={HANDLE_RADIUS}
        className="fill-indigo-500 stroke-white stroke-2 pointer-events-none"
        aria-hidden
      />
      {selected && (
        <EdgeLabelRenderer>
          <button
            type="button"
            className="nodrag nopan absolute w-5 h-5 rounded-full bg-white border border-slate-300 text-slate-600 text-xs leading-none hover:bg-red-50 hover:text-red-600 hover:border-red-300 shadow-sm"
            style={{
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
              pointerEvents: 'all',
            }}
            title="Move child under organization"
            aria-label="Detach hierarchy edge"
            onClick={handleDelete}
          >
            ×
          </button>
        </EdgeLabelRenderer>
      )}
    </>
  )
}

HierarchyEdge.propTypes = {
  id: PropTypes.string,
  target: PropTypes.string,
  sourceX: PropTypes.number,
  sourceY: PropTypes.number,
  targetX: PropTypes.number,
  targetY: PropTypes.number,
  sourcePosition: PropTypes.string,
  targetPosition: PropTypes.string,
  markerEnd: PropTypes.oneOfType([PropTypes.string, PropTypes.object]),
  selected: PropTypes.bool,
}
