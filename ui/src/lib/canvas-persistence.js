import { PRODUCT_STORAGE_PREFIX } from './product-storage-keys.js'

const STORAGE_PREFIX = `${PRODUCT_STORAGE_PREFIX}canvas:`

export const getCanvasStorageKey = (scope, designVersion = 1) =>
  `${STORAGE_PREFIX}${scope}:v${designVersion}`

export const loadCanvasPositions = (storageKey) => {
  try {
    const raw = localStorage.getItem(storageKey)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' ? parsed : null
  } catch {
    return null
  }
}

export const clearCanvasPositions = (storageKey) => {
  if (!storageKey) return
  try {
    localStorage.removeItem(storageKey)
  } catch {
    /* private mode */
  }
}

export const saveCanvasPositions = (storageKey, nodes) => {
  if (!storageKey || !nodes?.length) return
  const positions = {}
  for (const node of nodes) {
    if (node?.id && node.position) {
      positions[node.id] = { x: node.position.x, y: node.position.y }
    }
  }
  try {
    localStorage.setItem(storageKey, JSON.stringify(positions))
  } catch {
    /* quota or private mode */
  }
}

/** canvasNodes (ReactFlow) wins; then localStorage; then block defaults. */
export const resolveNodePositions = (blockDefs, canvasNodes, storageKey) => {
  const stored = loadCanvasPositions(storageKey)
  const positions = new Map()
  for (const node of canvasNodes || []) {
    if (node?.id && node.position) {
      positions.set(node.id, node.position)
    }
  }
  for (const block of blockDefs) {
    if (positions.has(block.id)) continue
    if (stored?.[block.id]) {
      positions.set(block.id, stored[block.id])
      continue
    }
    positions.set(block.id, { x: block.x, y: block.y })
  }
  return positions
}

export const edgesFromCanvas = (canvasEdges, defaultEdges, markerType) => {
  const source = canvasEdges?.length ? canvasEdges : defaultEdges
  return source.map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    markerEnd: markerType ? { type: markerType } : undefined,
  }))
}
