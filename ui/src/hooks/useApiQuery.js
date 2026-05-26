import { useQuery } from '@tanstack/react-query'
import { request } from '../studio/api'
import { getStructure } from '../studio/workspace-api'

export const useProjects = () =>
  useQuery({
    queryKey: ['projects'],
    queryFn: () => request('/api/projects'),
  })

export const useWorkspaceStructure = (orgId) =>
  useQuery({
    queryKey: ['workspace', 'structure', orgId || 'all'],
    queryFn: () => getStructure(orgId || undefined),
    enabled: orgId !== '',
  })

export const useHealth = () =>
  useQuery({
    queryKey: ['health'],
    queryFn: () => request('/api/health'),
    refetchInterval: 30_000,
  })
