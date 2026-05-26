import { computeHierarchyLayout, mergePositions } from './layout'

export const buildReactFlowData = (flatNodes, tree, callbacks, savedPositions) => {
  if (!flatNodes?.length) return { rfNodes: [], rfEdges: [] }
  const computed = computeHierarchyLayout(tree)
  const positions = mergePositions(computed, savedPositions)
  const childCountMap = {}
  flatNodes.forEach((n) => {
    if (n.parent_id) childCountMap[n.parent_id] = (childCountMap[n.parent_id] || 0) + 1
  })
  const rfNodes = flatNodes.map((node) => ({
    id: node.id,
    type: node.type,
    position: positions[node.id] || { x: 400, y: 200 },
    data: {
      id: node.id,
      display_name: node.display_name,
      project_id: node.project_id,
      nodeType: node.type,
      childCount: childCountMap[node.id] || 0,
      status: node.summary?.metadata_stale
        ? 'stale'
        : (node.summary?.status ?? 'default'),
      callbacks,
    },
    deletable: node.type !== 'organization',
  }))
  const rfEdges = flatNodes
    .filter((n) => n.parent_id)
    .map((n) => ({
      id: `h-${n.parent_id}-${n.id}`,
      source: n.parent_id,
      target: n.id,
      type: 'hierarchy',
      animated: false,
      reconnectable: true,
    }))
  return { rfNodes, rfEdges }
}
