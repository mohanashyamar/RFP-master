import { toast } from 'sonner'
import { retagOrganization, syncOrgProjects } from '../studio/org-api'

export const runOrgRetag = async (orgId) => {
  const res = await retagOrganization(orgId)
  toast.success(`Updated ${res.chunks_updated ?? 0} chunk metadata rows`)
  return res
}

export const runOrgSyncProjects = async (orgId, queryClient) => {
  const res = await syncOrgProjects(orgId)
  queryClient.invalidateQueries({ queryKey: ['workspace', 'structure', orgId] })
  toast.success('Unlinked libraries attached to organization')
  return res
}
