import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  createStructureNode,
  deleteStructureNode,
  detachStructureNode,
  moveStructureNode,
  updateStructureNode,
} from '../studio/workspace-api'

export const useStructureMutations = () => {
  const queryClient = useQueryClient()
  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ['workspace', 'structure'] })

  const createNode = useMutation({
    mutationFn: createStructureNode,
    onSuccess: () => {
      invalidate()
      toast.success('Node created')
    },
    onError: (err) => toast.error(err.message),
  })

  const updateNode = useMutation({
    mutationFn: ({ nodeId, body }) => updateStructureNode(nodeId, body),
    onSuccess: () => invalidate(),
    onError: (err) => toast.error(err.message),
  })

  const moveNode = useMutation({
    mutationFn: ({ nodeId, body }) => moveStructureNode(nodeId, body),
    onSuccess: () => invalidate(),
    onError: (err) => {
      const message = err?.message || 'Failed to update hierarchy'
      console.error(`Structure move failed: ${message}`)
      toast.error(message)
    },
  })

  const detachNode = useMutation({
    mutationFn: ({ nodeId }) => detachStructureNode(nodeId),
    onSuccess: () => invalidate(),
    onError: (err) => {
      const message = err?.message || 'Failed to remove hierarchy link'
      console.error(`Structure detach failed: ${message}`)
      toast.error(message)
    },
  })

  const deleteNode = useMutation({
    mutationFn: ({ nodeId, options }) => deleteStructureNode(nodeId, options),
    onSuccess: () => {
      invalidate()
      toast.success('Node removed')
    },
    onError: (err, { nodeId }) => {
      const message = err?.message || 'Failed to remove node'
      const alreadyGone =
        /not found/i.test(message) && /node/i.test(message)
      if (alreadyGone) {
        invalidate()
        toast.info('This node was already removed. Structure refreshed.')
        return
      }
      console.error(`Structure delete failed node=${nodeId}: ${message}`)
      toast.error(message)
    },
  })

  return { createNode, updateNode, moveNode, detachNode, deleteNode, invalidate }
}
