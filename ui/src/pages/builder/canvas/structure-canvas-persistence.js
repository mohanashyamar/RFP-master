import { saveCanvasPositions } from '../../../lib/canvas-persistence'
import { STRUCTURE_CANVAS_STORAGE_KEY } from './organization-structure-constants'

export function persistStructureCanvasPositions(savedPositionsRef, nodesOrNode) {
  const patch = Array.isArray(nodesOrNode)
    ? Object.fromEntries(nodesOrNode.map((n) => [n.id, n.position]))
    : { [nodesOrNode.id]: nodesOrNode.position }
  savedPositionsRef.current = { ...savedPositionsRef.current, ...patch }
  saveCanvasPositions(
    STRUCTURE_CANVAS_STORAGE_KEY,
    Object.entries(savedPositionsRef.current).map(([id, position]) => ({ id, position })),
  )
}
