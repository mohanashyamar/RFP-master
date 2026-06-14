import { canDropOnParent } from '../../studio/structure-rules-utils'

export const DRAG_REPARENT_MIN_PX = 8

const NODE_WIDTH = 210
const NODE_HEIGHT = 120

/** Collect descendant node ids (excluding start). */
export function collectDescendantIds(nodesById, nodeId) {
  const out = new Set()
  const stack = [nodeId]
  while (stack.length) {
    const current = stack.pop()
    Object.values(nodesById || {}).forEach((n) => {
      if (n.parent_id === current && !out.has(n.id)) {
        out.add(n.id)
        stack.push(n.id)
      }
    })
  }
  return out
}

function nodeCenter(position) {
  return {
    x: position.x + NODE_WIDTH / 2,
    y: position.y + NODE_HEIGHT / 2,
  }
}

function pointInNode(center, position) {
  return (
    center.x >= position.x
    && center.x <= position.x + NODE_WIDTH
    && center.y >= position.y
    && center.y <= position.y + NODE_HEIGHT
  )
}

/** Node under drag center, regardless of placement rules. */
export function findOverlappedNode({ draggedNode, rfNodes, nodesById }) {
  if (!draggedNode) return null
  const center = nodeCenter(draggedNode.position)
  const descendants = collectDescendantIds(nodesById, draggedNode.id)
  for (const candidate of rfNodes) {
    if (candidate.id === draggedNode.id) continue
    if (descendants.has(candidate.id)) continue
    if (!pointInNode(center, candidate.position)) continue
    return nodesById[candidate.id] || null
  }
  return null
}

/** Find valid parent when dragged node center overlaps another node. */
export function findReparentTarget({
  draggedNode,
  rfNodes,
  nodesById,
  structureRules,
}) {
  if (!draggedNode || draggedNode.type === 'organization') return null
  const center = nodeCenter(draggedNode.position)
  const descendants = collectDescendantIds(nodesById, draggedNode.id)
  const dragged = nodesById[draggedNode.id]
  if (!dragged) return null

  for (const candidate of rfNodes) {
    if (candidate.id === draggedNode.id) continue
    if (descendants.has(candidate.id)) continue
    if (!pointInNode(center, candidate.position)) continue
    const parent = nodesById[candidate.id]
    if (!parent) continue
    if (!canDropOnParent(structureRules, dragged.type, parent.type)) continue
    return parent.id
  }
  return null
}

export function isValidHierarchyConnect({ sourceId, targetId, nodesById, structureRules }) {
  if (!sourceId || !targetId || sourceId === targetId) return false
  const child = nodesById[targetId]
  const parent = nodesById[sourceId]
  if (!child || !parent) return false
  if (child.type === 'organization') return false
  const descendants = collectDescendantIds(nodesById, targetId)
  if (descendants.has(sourceId)) return false
  return canDropOnParent(structureRules, child.type, parent.type)
}

/** Infer sibling order from vertical drop position on the canvas. */
export function computeInsertionSortOrder({ rfNodes, nodesById, parentId, draggedNodeId, dropY }) {
  const siblings = rfNodes
    .filter((n) => {
      if (n.id === draggedNodeId) return false
      const meta = nodesById[n.id]
      return meta?.parent_id === parentId
    })
    .sort((a, b) => (a.position?.y ?? 0) - (b.position?.y ?? 0))
  let order = 0
  for (const sibling of siblings) {
    const midY = (sibling.position?.y ?? 0) + NODE_HEIGHT / 2
    if (dropY > midY) order += 1
  }
  return order
}
