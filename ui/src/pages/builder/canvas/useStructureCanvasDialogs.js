import { useCallback } from 'react'
import { toast } from 'sonner'

export function useStructureCanvasDialogs({
  structureReadOnlyRef,
  mutations,
  addDialog,
  setAddDialog,
  deleteTarget,
  setDeleteTarget,
  bulkDeleteIds,
  clearBulkDelete,
  selectedNodeId,
  setSelectedNodeId,
}) {
  const handleTreeMove = useCallback(
    (nodeId, body) => {
      if (structureReadOnlyRef.current) return Promise.resolve()
      return mutations.moveNode.mutateAsync({ nodeId, body })
    },
    [mutations.moveNode, structureReadOnlyRef],
  )

  const handleAddConfirm = useCallback(
    async (fields) => {
      if (!addDialog) return
      try {
        const result = await mutations.createNode.mutateAsync({
          type: addDialog.childType,
          display_name: fields.display_name,
          parent_id: addDialog.parentId,
          ...(fields.project_id && { project_id: fields.project_id }),
        })
        setAddDialog(null)
        if (result?.node?.id) setSelectedNodeId(result.node.id)
      } catch {
        /* toast from mutation */
      }
    },
    [addDialog, mutations.createNode, setAddDialog, setSelectedNodeId],
  )

  const handleDeleteConfirm = useCallback(
    async ({ cascade, hardProject }) => {
      if (!deleteTarget) return
      const targetId = deleteTarget.id
      try {
        await mutations.deleteNode.mutateAsync({
          nodeId: targetId,
          options: { cascade, hardProject },
        })
      } catch (err) {
        const message = err?.message || ''
        if (!/not found/i.test(message)) return
      }
      setDeleteTarget(null)
      if (selectedNodeId === targetId) setSelectedNodeId(null)
    },
    [deleteTarget, mutations.deleteNode, selectedNodeId, setDeleteTarget, setSelectedNodeId],
  )

  const handleBulkDeleteConfirm = useCallback(async () => {
    if (!bulkDeleteIds?.length) return
    const ids = [...bulkDeleteIds]
    clearBulkDelete()
    try {
      for (const nodeId of ids) {
        await mutations.deleteNode.mutateAsync({
          nodeId,
          options: { cascade: true, hardProject: false },
        })
      }
      setSelectedNodeId(null)
      toast.success(`Removed ${ids.length} nodes.`)
    } catch {
      /* toast from mutation */
    }
  }, [bulkDeleteIds, clearBulkDelete, mutations.deleteNode, setSelectedNodeId])

  return {
    handleTreeMove,
    handleAddConfirm,
    handleDeleteConfirm,
    handleBulkDeleteConfirm,
  }
}
