/**
 * Hierarchy layout algorithm for the platform canvas.
 * Centers each internal node over its children column.
 * Leaf nodes claim sequential Y slots; parents center themselves.
 */

const NODE_H = 90
const VERT_GAP = 24

export const LEVEL_X = {
  organization: 340,
  division: 640,
  team: 940,
  collection: 1240,
}

const COMPACT_LEVEL_X = {
  organization: 40,
  division: 220,
  team: 400,
  collection: 560,
}

const COMPACT_LAYOUT_MAX_NODES = 12

/** Tighter columns when the org has few nodes (avoids huge empty canvas). */
export function resolveLevelX(nodeCount = 0) {
  if (nodeCount > 0 && nodeCount <= COMPACT_LAYOUT_MAX_NODES) {
    return COMPACT_LEVEL_X
  }
  return LEVEL_X
}

export function computeHierarchyLayout(tree, nodeCount = 0) {
  if (!tree?.length) return {}
  const levelX = resolveLevelX(nodeCount)
  const positions = {}
  let nextLeafY = 0

  function layoutNode(node) {
    const x = levelX[node.type] ?? levelX.organization
    const children = node.children || []

    if (children.length === 0) {
      positions[node.id] = { x, y: nextLeafY }
      const topY = nextLeafY
      nextLeafY += NODE_H + VERT_GAP
      return { topY, bottomY: topY + NODE_H }
    }

    const childBounds = children.map((child) => layoutNode(child))
    const topY = childBounds[0].topY
    const bottomY = childBounds[childBounds.length - 1].bottomY
    const centerY = (topY + bottomY) / 2 - NODE_H / 2
    positions[node.id] = { x, y: centerY }

    return {
      topY: Math.min(centerY, topY),
      bottomY: Math.max(centerY + NODE_H, bottomY),
    }
  }

  tree.forEach((root) => layoutNode(root))
  return positions
}

/** Merge computed positions with user-saved positions. Saved wins for nodes the user moved. */
export function mergePositions(computed, saved) {
  if (!saved) return computed
  return { ...computed, ...saved }
}