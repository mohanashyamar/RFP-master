import { useQuery } from '@tanstack/react-query'
import { request } from '../studio/api'
import { getStructure } from '../studio/workspace-api'

export const useProjects = () =>
  useQuery({
    queryKey: ['projects'],
    queryFn: () => request('/api/projects'),
  })

export const useWorkspaceStructure = () =>
  useQuery({
    queryKey: ['workspace', 'structure'],
    queryFn: getStructure,
  })

export const useHealth = () =>
  useQuery({
    queryKey: ['health'],
    queryFn: () => request('/api/health'),
    refetchInterval: 30_000,
  })
