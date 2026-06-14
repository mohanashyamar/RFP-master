import { getCanvasStorageKey } from '../../../lib/canvas-persistence'
import { OrgNode } from './nodes/OrgNode'
import { DivisionNode } from './nodes/DivisionNode'
import { TeamNode } from './nodes/TeamNode'
import { CollectionNode } from './nodes/CollectionNode'
import { HierarchyEdge } from './edges/HierarchyEdge'

export const STRUCTURE_CANVAS_STORAGE_KEY = getCanvasStorageKey('platform', 2)
export const COMPACT_LAYOUT_TOAST_SUFFIX = 'structure-compact-layout-toast'

export const STRUCTURE_NODE_TYPES = {
  organization: OrgNode,
  division: DivisionNode,
  team: TeamNode,
  collection: CollectionNode,
}

export const STRUCTURE_EDGE_TYPES = {
  hierarchy: HierarchyEdge,
}

const MINIMAP_NODE_COLORS = {
  organization: '#475569',
  division: '#6366f1',
  team: '#818cf8',
  collection: '#3b82f6',
}

const MINIMAP_NODE_COLOR_DEFAULT = '#94a3b8'

export function getStructureMinimapNodeColor(node) {
  return MINIMAP_NODE_COLORS[node.type] ?? MINIMAP_NODE_COLOR_DEFAULT
}
