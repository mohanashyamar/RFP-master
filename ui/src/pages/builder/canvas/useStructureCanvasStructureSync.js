import { useEffect, useRef } from 'react'
import { toast } from 'sonner'
import { saveCanvasPositions } from '../../../lib/canvas-persistence'
import { getStoredValue, setStoredValue } from '../../../lib/product-storage-keys.js'
import { buildReactFlowData } from './platformCanvasLayout'
import {
  COMPACT_LAYOUT_TOAST_SUFFIX,
  STRUCTURE_CANVAS_STORAGE_KEY,
} from './organization-structure-constants'

export function useStructureCanvasStructureSync({
  structure,
  structureLayoutKey,
  flatNodes,
  tree,
  nodeCallbacks,
  structureRules,
  selectedNodeId,
  setSelectedNodeId,
  setNodes,
  setEdges,
  savedPositionsRef,
  scheduleStructureFit,
  clearHistory,
  structureReadOnly = false,
}) {
  const structureSnapshotRef = useRef('')

  useEffect(() => {
    if (!structure) return
    if (structureLayoutKey === structureSnapshotRef.current) return
    clearHistory()
    structureSnapshotRef.current = structureLayoutKey

    const liveIds = new Set(flatNodes.map((n) => n.id))
    if (savedPositionsRef.current) {
      const pruned = Object.fromEntries(
        Object.entries(savedPositionsRef.current).filter(([id]) => liveIds.has(id)),
      )
      savedPositionsRef.current = pruned
      saveCanvasPositions(
        STRUCTURE_CANVAS_STORAGE_KEY,
        Object.entries(pruned).map(([id, position]) => ({ id, position })),
      )
    }
    if (selectedNodeId && !liveIds.has(selectedNodeId)) {
      setSelectedNodeId(null)
    }

    const { rfNodes, rfEdges, discardedStretchedSaved } = buildReactFlowData(
      flatNodes,
      tree,
      nodeCallbacks,
      savedPositionsRef.current,
      structureRules,
      structureReadOnly,
    )
    if (discardedStretchedSaved) {
      const compact = Object.fromEntries(rfNodes.map((n) => [n.id, n.position]))
      savedPositionsRef.current = compact
      saveCanvasPositions(
        STRUCTURE_CANVAS_STORAGE_KEY,
        Object.entries(compact).map(([id, position]) => ({ id, position })),
      )
      if (!getStoredValue(sessionStorage, COMPACT_LAYOUT_TOAST_SUFFIX)) {
        toast.info(
          'Applied compact layout. Use Reset layout on the canvas if you had custom positions.',
        )
        setStoredValue(sessionStorage, COMPACT_LAYOUT_TOAST_SUFFIX, '1')
      }
    }
    setNodes(rfNodes)
    setEdges(rfEdges)
    scheduleStructureFit()
  }, [
    structure,
    structureLayoutKey,
    flatNodes,
    tree,
    nodeCallbacks,
    structureRules,
    selectedNodeId,
    setSelectedNodeId,
    setNodes,
    setEdges,
    scheduleStructureFit,
    clearHistory,
    savedPositionsRef,
  ])
}
