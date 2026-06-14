import { MarkerType } from '@xyflow/react'
import {
  edgesFromCanvas,
  getCanvasStorageKey,
  resolveNodePositions,
} from '../../../lib/canvas-persistence'
import { PLATFORM_BLOCKS, PLATFORM_EDGES, summarizePlatformBlock } from './platform-blocks'

export const getPlatformCanvasScope = (orgId) => `platform-${orgId}`

export function buildPlatformEdges(canvasEdges) {
  return edgesFromCanvas(canvasEdges, PLATFORM_EDGES, MarkerType.ArrowClosed)
}

export function buildPlatformNodes(design, selectedBlockId, orgId) {
  const version = design?.design_version ?? 1
  const storageKey = getCanvasStorageKey(getPlatformCanvasScope(orgId), version)
  const blockDefs = PLATFORM_BLOCKS.map((b) => ({ id: b.id, x: b.x, y: b.y }))
  const positions = resolveNodePositions(blockDefs, design?.canvas?.nodes, storageKey)
  const blocks = design?.blocks || {}

  return PLATFORM_BLOCKS.map((block) => ({
    id: block.id,
    type: 'platformBlock',
    position: positions.get(block.id) || { x: block.x, y: block.y },
    data: {
      blockId: block.id,
      label: block.label,
      summary: summarizePlatformBlock(block.id, blocks),
      selected: selectedBlockId === block.id,
      configured: Boolean(blocks[block.id]),
    },
    selected: selectedBlockId === block.id,
  }))
}

export function serializePlatformCanvas(nodes, edges) {
  return {
    nodes: nodes.map((node) => ({
      id: node.id,
      type: node.type || 'platformBlock',
      position: node.position,
      data: { blockId: node.id },
    })),
    edges: edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
    })),
  }
}
