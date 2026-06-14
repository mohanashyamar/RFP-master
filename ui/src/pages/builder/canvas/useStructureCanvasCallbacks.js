import { useMemo, useRef } from 'react'
import { toast } from 'sonner'
import { sanitizeInternalPath } from '../../../lib/safe-internal-path'
import { patchOrganization } from '../../../studio/workspace-api'
import { isStructureFloating } from '../../studio/structure-floating'

export function useStructureCanvasCallbacks({
  structureReadOnlyRef,
  mutations,
  nodesById,
  recordHistory,
  routes,
  navigate,
  setSearchParams,
  setAddDialog,
  setDeleteTarget,
  setSelectedEdgeId,
  setEdges,
}) {
  const mutationsRef = useRef(mutations)
  mutationsRef.current = mutations
  const recordHistoryRef = useRef(recordHistory)
  recordHistoryRef.current = recordHistory
  const nodesByIdRef = useRef(nodesById)
  nodesByIdRef.current = nodesById
  const callbacksRef = useRef({})

  callbacksRef.current = {
    onRenameOrg: async (newName) => {
      if (structureReadOnlyRef.current) return
      try {
        await patchOrganization({ display_name: newName })
        mutationsRef.current.invalidate()
      } catch (e) {
        toast.error(e.message)
      }
    },
    onRenameNode: (nodeId, newName) => {
      if (structureReadOnlyRef.current) return
      mutationsRef.current.updateNode.mutate({ nodeId, body: { display_name: newName } })
    },
    onAddChild: (parentId, childType) => {
      if (structureReadOnlyRef.current) return
      setAddDialog({ parentId, childType })
    },
    onDelete: (nodeId) => {
      if (structureReadOnlyRef.current) return
      const n = nodesByIdRef.current[nodeId]
      if (n && n.type !== 'organization') setDeleteTarget(n)
    },
    onOpenLibrary: (projectId) =>
      navigate(sanitizeInternalPath(routes.libraryDocuments(projectId), routes.libraries)),
    onOpenPipeline: (projectId) => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev)
        next.set('pipeline', projectId)
        return next
      })
    },
    onReparent: (childId, parentId) => {
      if (structureReadOnlyRef.current) return
      if (!childId || !parentId) return
      recordHistoryRef.current?.()
      mutationsRef.current.moveNode.mutateAsync({
        nodeId: childId,
        body: { parent_id: parentId, sort_order: 0 },
      })
    },
    onDisconnectLink: (childId) => {
      if (!childId) return
      callbacksRef.current.handleDetachNode(childId)
    },
    handleDetachNode: async (childId) => {
      if (structureReadOnlyRef.current) return
      const child = nodesByIdRef.current[childId]
      if (!child || child.type === 'organization') return
      if (!child.parent_id || isStructureFloating(child)) {
        setSelectedEdgeId(null)
        setEdges((eds) => eds.filter((e) => e.target !== childId))
        toast.info('This node is already unlinked. Draw a connection to place it.')
        return
      }
      try {
        recordHistoryRef.current?.()
        await mutationsRef.current.detachNode.mutateAsync({ nodeId: childId })
        setSelectedEdgeId(null)
        setEdges((eds) => eds.filter((e) => e.target !== childId))
        toast.success('Link removed. Draw a connection to place this node.')
      } catch (err) {
        const message = err?.message || 'Failed to remove hierarchy link'
        console.error(`Structure detach failed: ${message}`)
      }
    },
  }

  const nodeCallbacks = useMemo(
    () => ({
      onRenameOrg: (name) => callbacksRef.current.onRenameOrg(name),
      onRenameNode: (id, name) => callbacksRef.current.onRenameNode(id, name),
      onAddChild: (parentId, childType) => callbacksRef.current.onAddChild(parentId, childType),
      onDelete: (id) => callbacksRef.current.onDelete(id),
      onOpenLibrary: (id) => callbacksRef.current.onOpenLibrary(id),
      onOpenPipeline: (id) => callbacksRef.current.onOpenPipeline(id),
      onReparent: (childId, parentId) => callbacksRef.current.onReparent(childId, parentId),
      onDisconnectLink: (childId) => callbacksRef.current.onDisconnectLink(childId),
    }),
    [],
  )

  return { callbacksRef, nodeCallbacks, nodesByIdRef }
}
