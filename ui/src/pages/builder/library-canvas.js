import { getCanvasStorageKey, resolveNodePositions } from '../../lib/canvas-persistence'

export const LIBRARY_BLOCKS = [
  { id: 'ingest', label: 'Sources', x: 40, y: 40 },
  { id: 'chunk', label: 'Chunking', x: 200, y: 40 },
  { id: 'retrieve', label: 'Search', x: 360, y: 40 },
  { id: 'generator', label: 'Generator', x: 520, y: 40 },
  { id: 'connect', label: 'Connect', x: 680, y: 40 },
]

export const LIBRARY_EDGES = [
  { id: 'e1', source: 'ingest', target: 'chunk' },
  { id: 'e2', source: 'chunk', target: 'retrieve' },
  { id: 'e3', source: 'retrieve', target: 'generator' },
  { id: 'e4', source: 'generator', target: 'connect' },
]

export const libraryNodeStyle = (blockId, selected) => ({
  border: selected === blockId ? '2px solid #4f46e5' : '1px solid #cbd5e1',
  borderRadius: 8,
  padding: 10,
  fontSize: 12,
  background: '#fff',
  minWidth: 100,
})

const libraryBlockNode = (block, selected, position) => ({
  id: block.id,
  type: 'default',
  position: position || { x: block.x, y: block.y },
  data: { label: block.label },
  style: libraryNodeStyle(block.id, selected),
})

export const nodesFromLibraryDesign = (design, selectedBlock, projectId) => {
  const version = design?.design_version ?? 1
  const storageKey = getCanvasStorageKey(`library:${projectId}`, version)
  const positions = resolveNodePositions(LIBRARY_BLOCKS, design?.canvas?.nodes, storageKey)
  return LIBRARY_BLOCKS.map((b) => libraryBlockNode(b, selectedBlock, positions.get(b.id)))
}
