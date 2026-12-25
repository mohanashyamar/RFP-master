import { useCallback } from 'react'
import { toast } from 'sonner'
import {
  clearCanvasPositions,
  loadCanvasPositions,
  saveCanvasPositions,
} from '../../../lib/canvas-persistence'
import { buildReactFlowData } from './platformCanvasLayout'
import { STRUCTURE_CANVAS_STORAGE_KEY } from './organization-structure-constants'

export function useStructureCanvasLayoutActions({
  structure,
  flatNodes,
  tree,
  nodeCallbacks,
  structureRules,
  savedPositionsRef,
  setNodes,
  setEdges,
  rfInstanceRef,
  fitViewOptions,
  recordHistory,
  structureReadOnly = false,
}) {
  const applyFlowLayout = useCallback(
    (savedOverride) => {
      if (!structure) return
      const { rfNodes, rfEdges, discardedStretchedSaved } = buildReactFlowData(
        flatNodes,
        tree,
        nodeCallbacks,
        savedOverride ?? savedPositionsRef.current,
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
      }
      setNodes(rfNodes)
      setEdges(rfEdges)
    },
    [structure, flatNodes, tree, nodeCallbacks, structureRules, structureReadOnly, setNodes, setEdges, savedPositionsRef],
  )

  const handleFitView = useCallback(() => {
    rfInstanceRef.current?.fitView({ ...fitViewOptions, duration: 200 })
  }, [fitViewOptions, rfInstanceRef])

  const handleZoomIn = useCallback(() => {
    rfInstanceRef.current?.zoomIn({ duration: 150 })
  }, [rfInstanceRef])

  const handleZoomOut = useCallback(() => {
    rfInstanceRef.current?.zoomOut({ duration: 150 })
  }, [rfInstanceRef])

  const handleAutoLayout = useCallback(() => {
    recordHistory()
    clearCanvasPositions(STRUCTURE_CANVAS_STORAGE_KEY)
    savedPositionsRef.current = {}
    applyFlowLayout({})
    toast.success('Applied hierarchy layout.')
    requestAnimationFrame(() => handleFitView())
  }, [applyFlowLayout, handleFitView, recordHistory, savedPositionsRef])

  const handleResetLayout = useCallback(() => {
    recordHistory()
    const stored = loadCanvasPositions(STRUCTURE_CANVAS_STORAGE_KEY) || {}
    savedPositionsRef.current = stored
    applyFlowLayout(stored)
    toast.success('Restored saved canvas positions.')
    requestAnimationFrame(() => handleFitView())
  }, [applyFlowLayout, handleFitView, recordHistory, savedPositionsRef])

  return {
    handleFitView,
    handleZoomIn,
    handleZoomOut,
    handleAutoLayout,
    handleResetLayout,
  }
}
