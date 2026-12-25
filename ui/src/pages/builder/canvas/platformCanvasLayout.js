import { isStructureFloating } from '../../studio/structure-floating'
import { resolveCanvasPositions } from './canvas-layout-merge'
import { computeHierarchyLayout } from './layout'
import { getAddOptionsForParent, nodeAllowsOutgoingConnections } from './node-add-options'

export const buildReactFlowData = (
  flatNodes,
  tree,
  callbacks,
  savedPositions,
  structureRules,
  structureReadOnly = false,
) => {
  if (!flatNodes?.length) {
    return { rfNodes: [], rfEdges: [], discardedStretchedSaved: false }
  }
  const computed = computeHierarchyLayout(tree, flatNodes.length)
  const { positions, discardedStretchedSaved } = resolveCanvasPositions({
    computed,
    saved: savedPositions,
    nodeCount: flatNodes.length,
  })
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
      allowedAddOptions: structureReadOnly
        ? []
        : getAddOptionsForParent(structureRules, node.type),
      showSourceHandle:
        !isStructureFloating(node)
        && nodeAllowsOutgoingConnections(structureRules, node.type),
      isFloating: isStructureFloating(node),
    },
    deletable: node.type !== 'organization',
  }))
  const rfEdges = flatNodes
    .filter((n) => n.parent_id && !isStructureFloating(n))
    .map((n) => ({
      id: `h-${n.parent_id}-${n.id}`,
      source: n.parent_id,
      target: n.id,
      type: 'hierarchy',
      animated: false,
      reconnectable: false,
      data: { detachDisabled: false },
    }))
  return { rfNodes, rfEdges, discardedStretchedSaved }
}
