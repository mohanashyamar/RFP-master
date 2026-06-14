import { useCallback, useRef } from 'react'
import { toast } from 'sonner'
import { isStructureFloating } from '../../studio/structure-floating'
import { canDropOnParent, describeInvalidPlacement } from '../../studio/structure-rules-utils'
import {
  DRAG_REPARENT_MIN_PX,
  computeInsertionSortOrder,
  findOverlappedNode,
  findReparentTarget,
  isValidHierarchyConnect,
} from './canvas-reparent'
import { persistStructureCanvasPositions } from './structure-canvas-persistence'

export function useStructureCanvasDrag({
  structureReadOnlyRef,
  nodes,
  edges,
  flatNodes,
  nodesById,
  nodesByIdRef,
  structureRules,
  mutations,
  recordHistory,
  savedPositionsRef,
  setEdges,
  setSelectedEdgeId,
  setDropTargetId,
  callbacksRef,
}) {
  const dragStartRef = useRef(null)
  const hadDropTargetRef = useRef(false)

  const persistNodePosition = useCallback(
    (node) => persistStructureCanvasPositions(savedPositionsRef, node),
    [savedPositionsRef],
  )

  const handleStructureReparent = useCallback(
    async (childId, parentId, sortOrder = 0) => {
      if (!childId || !parentId) return
      const child = nodesByIdRef.current[childId]
      if (child?.parent_id === parentId) {
        toast.info('This node is already under that parent.')
        return
      }
      recordHistory()
      try {
        await mutations.moveNode.mutateAsync({
          nodeId: childId,
          body: { parent_id: parentId, sort_order: sortOrder },
        })
      } catch (err) {
        const message = err?.message || 'Failed to update hierarchy'
        console.error(`Structure reparent failed: ${message}`)
      }
    },
    [mutations, recordHistory, nodesByIdRef],
  )

  const onConnect = useCallback(
    (connection) => {
      if (structureReadOnlyRef.current) return
      const { source, target } = connection
      const child = nodesById[target]
      const parent = nodesById[source]
      if (!child || !parent) return
      if (!isValidHierarchyConnect({ sourceId: source, targetId: target, nodesById, structureRules })) {
        toast.error(describeInvalidPlacement(child.type, parent.type))
        return
      }
      const sortOrder = flatNodes.filter((n) => n.parent_id === source && n.id !== target).length
      handleStructureReparent(target, source, sortOrder)
    },
    [flatNodes, nodesById, structureRules, handleStructureReparent, structureReadOnlyRef],
  )

  const onReconnect = useCallback(
    (_oldEdge, newConnection) => {
      if (structureReadOnlyRef.current) return
      const source = newConnection.source
      const target = newConnection.target
      if (!source || !target) {
        toast.info('Release on a valid parent node to reconnect.')
        return
      }
      if (!isValidHierarchyConnect({ sourceId: source, targetId: target, nodesById, structureRules })) {
        const child = nodesById[target]
        const parent = nodesById[source]
        if (child && parent) {
          toast.error(describeInvalidPlacement(child.type, parent.type))
        }
        return
      }
      const sortOrder = flatNodes.filter((n) => n.parent_id === source && n.id !== target).length
      handleStructureReparent(target, source, sortOrder)
    },
    [flatNodes, nodesById, structureRules, handleStructureReparent, structureReadOnlyRef],
  )

  const onNodeDragStart = useCallback(
    (evt, node) => {
      recordHistory()
      dragStartRef.current = { id: node.id, x: evt.clientX, y: evt.clientY }
    },
    [recordHistory],
  )

  const detachEdgeLink = useCallback(
    (edgeId) => {
      const edge = edges.find((e) => e.id === edgeId)
      if (!edge?.target) return
      const child = nodesById[edge.target]
      if (!child?.parent_id || child.parent_id !== edge.source || isStructureFloating(child)) {
        setSelectedEdgeId(null)
        setEdges((eds) => eds.filter((e) => e.id !== edgeId))
        if (child && child.type !== 'organization') {
          toast.info('This node is already unlinked. Draw a connection to place it.')
        }
        return
      }
      callbacksRef.current.handleDetachNode(edge.target)
    },
    [edges, nodesById, setEdges, setSelectedEdgeId, callbacksRef],
  )

  const onNodeDrag = useCallback(
    (evt, node) => {
      if (node.type === 'organization' || evt.altKey) {
        setDropTargetId(null)
        return
      }
      const targetId = findReparentTarget({
        draggedNode: node,
        rfNodes: nodes,
        nodesById,
        structureRules,
      })
      setDropTargetId(targetId)
      hadDropTargetRef.current = Boolean(targetId)
    },
    [nodes, nodesById, structureRules, setDropTargetId],
  )

  const onNodeDragStop = useCallback(
    (evt, node) => {
      setDropTargetId(null)
      const start = dragStartRef.current
      dragStartRef.current = null
      const movedEnough =
        start
        && start.id === node.id
        && (Math.abs(evt.clientX - start.x) > DRAG_REPARENT_MIN_PX
          || Math.abs(evt.clientY - start.y) > DRAG_REPARENT_MIN_PX)
      if (node.type === 'organization') {
        persistNodePosition(node)
        return
      }
      if (evt.altKey) {
        persistNodePosition(node)
        return
      }
      const newParentId = findReparentTarget({
        draggedNode: node,
        rfNodes: nodes,
        nodesById,
        structureRules,
      })
      const dragged = nodesById[node.id]
      if (newParentId && newParentId !== dragged?.parent_id) {
        if (structureReadOnlyRef.current) {
          persistNodePosition(node)
          return
        }
        handleStructureReparent(node.id, newParentId, computeInsertionSortOrder({
          rfNodes: nodes,
          nodesById,
          parentId: newParentId,
          draggedNodeId: node.id,
          dropY: node.position.y,
        }))
      } else if (movedEnough && dragged) {
        const overlapped = findOverlappedNode({ draggedNode: node, rfNodes: nodes, nodesById })
        if (isStructureFloating(dragged)) {
          toast.info(
            'Drag this node onto a valid parent (organization, division, or team) to place it.',
          )
        } else if (overlapped && !canDropOnParent(structureRules, dragged.type, overlapped.type)) {
          toast.error(describeInvalidPlacement(dragged.type, overlapped.type))
        }
      }
      hadDropTargetRef.current = false
      persistNodePosition(node)
    },
    [
      nodes,
      nodesById,
      structureRules,
      persistNodePosition,
      handleStructureReparent,
      setDropTargetId,
      structureReadOnlyRef,
    ],
  )

  return {
    onConnect,
    onReconnect,
    onNodeDrag,
    onNodeDragStart,
    onNodeDragStop,
    detachEdgeLink,
    persistNodePosition,
  }
}
