import { STRUCTURE_FLOATING_TAG } from './structure-floating'

export const buildNodesById = (nodes) =>
  Object.fromEntries((nodes || []).map((n) => [n.id, n]))

export const findNodePath = (nodesById, targetId) => {
  const path = []
  let current = nodesById[targetId]
  while (current) {
    path.unshift(current.display_name)
    current = current.parent_id ? nodesById[current.parent_id] : null
  }
  return path
}

export const collectInheritedTags = (node, nodesById) => {
  if (!node?.parent_id) return []
  const inherited = []
  let current = nodesById[node.parent_id]
  while (current) {
    if (current.default_tags) {
      Object.entries(current.default_tags).forEach(([key, value]) => {
        if (!value || key === STRUCTURE_FLOATING_TAG) return
        inherited.push({ key, value, from: current.display_name })
      })
    }
    current = current.parent_id ? nodesById[current.parent_id] : null
  }
  return inherited
}
