import { MarkerType } from '@xyflow/react'
import {
  edgesFromCanvas,
  getCanvasStorageKey,
  resolveNodePositions,
} from '../../../lib/canvas-persistence'
import { LIBRARY_BLOCKS, LIBRARY_EDGES, summarizeBlock } from './pipeline-blocks'
import { listOptionalBlocksOnCanvas } from './pipeline-extension-blocks'

export const getLibraryCanvasScope = (projectId) => `library-${projectId}`

export function buildPipelineEdges(canvasEdges) {
  return edgesFromCanvas(canvasEdges, LIBRARY_EDGES, MarkerType.ArrowClosed)
}

function blockDefsForDesign(design) {
  const optional = listOptionalBlocksOnCanvas(design)
  const optionalDefs = optional.map((b) => ({
    id: b.id,
    label: b.label,
    x: b.defaultPosition.x,
    y: b.defaultPosition.y,
  }))
  return [...LIBRARY_BLOCKS, ...optionalDefs]
}

export function buildPipelineNodes(design, selectedBlockId, projectId, extras = {}) {
  const version = design?.design_version ?? 1
  const scope = getLibraryCanvasScope(projectId)
  const storageKey = getCanvasStorageKey(scope, version)
  const blockDefs = blockDefsForDesign(design)
  const positions = resolveNodePositions(
    blockDefs.map((b) => ({ id: b.id, x: b.x, y: b.y })),
    design?.canvas?.nodes,
    storageKey,
  )
  const blocks = design?.blocks || {}

  return blockDefs.map((block) => ({
    id: block.id,
    type: 'pipelineBlock',
    position: positions.get(block.id) || { x: block.x, y: block.y },
    data: {
      blockId: block.id,
      label: block.label,
      summary: summarizeBlock(block.id, blocks),
      selected: selectedBlockId === block.id,
      optional: !LIBRARY_BLOCKS.some((b) => b.id === block.id),
      templateDropActive: Boolean(extras.templateDropActive && block.id === 'generator'),
    },
    selected: selectedBlockId === block.id,
  }))
}

export function serializePipelineCanvas(nodes, edges) {
  return {
    nodes: nodes.map((node) => ({
      id: node.id,
      type: node.type || 'pipelineBlock',
      position: node.position,
      data: { blockId: node.id, optional: node.data?.optional || false },
    })),
    edges: edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
    })),
  }
}
