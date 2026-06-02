import PropTypes from 'prop-types'
import { BaseEdge, EdgeLabelRenderer, getSmoothStepPath, useReactFlow } from '@xyflow/react'

const HANDLE_RADIUS = 6
const EDGE_INTERACTION_WIDTH = 20
const REMOVE_LINK_LABEL = 'Remove hierarchy link (node stays on canvas until you connect it elsewhere)'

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
  data,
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
  const detachDisabled = Boolean(data?.detachDisabled)

  const handleDetach = (event) => {
    event.stopPropagation()
    if (detachDisabled) return
    const rfNodes = getNodes()
    const childNode = rfNodes.find((n) => n.id === target)
    if (!childNode || childNode.type === 'organization') return
    childNode.data?.callbacks?.onDisconnectLink?.(target)
  }

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        interactionWidth={EDGE_INTERACTION_WIDTH}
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
            disabled={detachDisabled}
            className="nodrag nopan absolute px-2 py-0.5 rounded-full bg-white border border-slate-300 text-slate-600 text-xs leading-tight hover:bg-red-50 hover:text-red-600 hover:border-red-300 shadow-sm disabled:opacity-50 disabled:pointer-events-none max-w-[12rem] text-center"
            style={{
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
              pointerEvents: 'all',
            }}
            title={REMOVE_LINK_LABEL}
            aria-label={REMOVE_LINK_LABEL}
            onClick={handleDetach}
          >
            Remove link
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
  data: PropTypes.shape({
    detachDisabled: PropTypes.bool,
  }),
}
