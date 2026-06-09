import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ProjectStatusBadge } from '../../components/ProjectStatusBadge'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { useTenantRoutes } from '../../hooks/useTenantRoutes'
import { listProjects } from '../../studio/api'
import { NAV } from '../../studio/copy'

export const LibrariesList = () => {
  const routes = useTenantRoutes()
  const { activeOrgId, organizations } = useOrg()
  const activeOrg = organizations.find((o) => o.id === activeOrgId)
  const { data: structureData, isLoading } = useWorkspaceStructure(activeOrgId)
  const { data: projectsData } = useQuery({
    queryKey: ['projects-list', activeOrgId],
    queryFn: () => listProjects(activeOrgId),
  })
  const runningIds = new Set(projectsData?.running_project_ids || [])
  const libraries = (structureData?.structure?.nodes || []).filter((n) => n.project_id)

  if (isLoading) {
    return <p className="text-sm text-slate-500">Loading libraries…</p>
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold text-slate-900">{NAV.libraries}</h2>
        <p className="text-sm text-slate-600 mt-1">
          Document collections for <strong>{activeOrg?.display_name || activeOrgId}</strong>.
          Upload and index files per library.
        </p>
      </div>
      {libraries.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-600 space-y-3">
          <p>No libraries yet. Add a collection in Organization structure first.</p>
          <Link
            to={routes.organizationStructure}
            className="inline-flex text-indigo-600 font-medium hover:underline"
          >
            {NAV.manageStructure} →
          </Link>
        </div>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2">
          {libraries.map((lib) => {
            const id = lib.project_id
            const label = lib.display_name || id
            const running = runningIds.has(id)
            return (
              <li key={id}>
                <Link
                  to={routes.libraryDocuments(id)}
                  className="block bg-white border border-slate-200 rounded-xl p-4 hover:border-indigo-300 hover:shadow-sm transition-shadow"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-slate-900">{label}</span>
                    <ProjectStatusBadge status={running ? 'running' : 'stopped'} />
                  </div>
                  <p className="text-xs text-slate-500 mt-1 font-mono">{id}</p>
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
