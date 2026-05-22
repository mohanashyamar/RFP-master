import { BaseEdge, getSmoothStepPath } from '@xyflow/react'

export function HierarchyEdge({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition }) {
  const [edgePath] = getSmoothStepPath({ sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition, borderRadius: 8 })
  return (
    <BaseEdge
      id={id}
      path={edgePath}
      style={{ stroke: '#94a3b8', strokeWidth: 1.5 }}
      markerEnd="url(#hierarchy-arrow)"
    />
  )
}
