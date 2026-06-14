import { useCallback, useRef, useState } from 'react'
import { toast } from 'sonner'
import {
  copyStructureCanvasSelection,
  pasteStructureCanvasPositions,
} from './structure-canvas-clipboard'

export function useStructureCanvasSelection({
  nodes,
  setNodes,
  nodesById,
  setSelectedNodeId,
  setSelectedEdgeId,
  recordHistory,
  persistNodePositions,
}) {
  const [selectedNodeIds, setSelectedNodeIds] = useState([])
  const [bulkDeleteIds, setBulkDeleteIds] = useState(null)
  const clipboardRef = useRef(null)

  const onSelectionChange = useCallback(
    ({ nodes: selNodes, edges: selEdges }) => {
      if (selNodes.length > 0) {
        const ids = selNodes.map((n) => n.id)
        setSelectedNodeIds(ids)
        setSelectedNodeId(ids[0])
        setSelectedEdgeId(null)
        return
      }
      setSelectedNodeIds([])
      if (selEdges.length > 0) {
        setSelectedNodeId(null)
        setSelectedEdgeId(selEdges[0].id)
        return
      }
      setSelectedNodeId(null)
      setSelectedEdgeId(null)
    },
    [setSelectedNodeId, setSelectedEdgeId],
  )

  const handleCopyLayout = useCallback(() => {
    const clip = copyStructureCanvasSelection(nodes)
    if (!clip) return false
    clipboardRef.current = clip
    toast.success('Copied node layout.')
    return true
  }, [nodes])

  const handlePasteLayout = useCallback(() => {
    if (!clipboardRef.current) return false
    recordHistory()
    const pasted = pasteStructureCanvasPositions(clipboardRef.current, setNodes)
    if (pasted) {
      persistNodePositions?.()
      toast.success('Pasted node layout.')
    }
    return pasted
  }, [recordHistory, setNodes, persistNodePositions])

  const handleBulkDeleteClick = useCallback(() => {
    const deletable = selectedNodeIds.filter((id) => {
      const node = nodesById[id]
      return node && node.type !== 'organization'
    })
    if (deletable.length === 0) return
    setBulkDeleteIds(deletable)
  }, [selectedNodeIds, nodesById])

  const clearBulkDelete = useCallback(() => setBulkDeleteIds(null), [])

  return {
    selectedNodeIds,
    bulkDeleteIds,
    setBulkDeleteIds,
    clearBulkDelete,
    onSelectionChange,
    handleCopyLayout,
    handlePasteLayout,
    handleBulkDeleteClick,
    clipboardRef,
  }
}
