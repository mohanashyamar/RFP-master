import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  createStructureNode,
  deleteStructureNode,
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
    onError: (err) => toast.error(err.message),
  })

  const deleteNode = useMutation({
    mutationFn: ({ nodeId, options }) => deleteStructureNode(nodeId, options),
    onSuccess: () => {
      invalidate()
      toast.success('Node removed')
    },
    onError: (err) => toast.error(err.message),
  })

  return { createNode, updateNode, moveNode, deleteNode, invalidate }
}
