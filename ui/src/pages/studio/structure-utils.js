export const buildNodesById = (nodes) =>
  Object.fromEntries((nodes || []).map((n) => [n.id, n]))

export const findNodePath = (nodes, targetId) => {
  const byId = buildNodesById(nodes)
  const path = []
  let current = byId[targetId]
  while (current) {
    path.unshift(current.display_name)
    current = current.parent_id ? byId[current.parent_id] : null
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
        if (value) inherited.push({ key, value, from: current.display_name })
      })
    }
    current = current.parent_id ? nodesById[current.parent_id] : null
  }
  return inherited
}
