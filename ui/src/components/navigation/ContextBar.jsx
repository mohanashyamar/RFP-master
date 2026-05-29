import { Link, useLocation } from 'react-router-dom'
import { useOrg } from '../../context/OrgContext'
import { useLibrary } from '../../context/LibraryContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { useQuery } from '@tanstack/react-query'
import { listProjects } from '../../studio/api'
import { NAV } from '../../studio/copy'
import { isVendorPath, isTenantPath } from '../../lib/product-mode'
import { parseLibraryProjectId, TENANT_ROUTES } from './nav-routes'

export const ContextBar = () => {
  const { pathname } = useLocation()
  const { organizations, activeOrgId, runningOrgIds, setActiveOrgId, isLoading: orgsLoading } = useOrg()
  const { activeProjectId, activeProjectDisplayName } = useLibrary()
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const { data: projectsData } = useQuery({
    queryKey: ['projects-list', activeOrgId],
    queryFn: () => listProjects(activeOrgId),
    enabled: Boolean(activeOrgId) && isTenantPath(pathname),
  })
  const routeProjectId = parseLibraryProjectId(pathname)
  const projectId = routeProjectId || activeProjectId
  const libraries = (structureData?.structure?.nodes || []).filter((n) => n.project_id)
  const libNode = libraries.find((l) => l.project_id === projectId)
  const libraryLabel = activeProjectDisplayName || libNode?.display_name || projectId
  const activeOrg = organizations.find((o) => o.id === activeOrgId)
  const runningIds = new Set(projectsData?.running_project_ids || [])
  const orgLibraryIds = libraries.map((node) => node.project_id).filter(Boolean)
  const orgWarmCount = orgLibraryIds.filter((id) => runningIds.has(id)).length
  const activeOrgRecord = organizations.find((o) => o.id === activeOrgId)
  const orgWarmMode = activeOrgRecord?.warm_mode
  const orgRunning = orgWarmCount > 0 || runningOrgIds.includes(activeOrgId)
  const orgStatusLabel = (() => {
    if (!orgRunning) return 'stopped'
    if (orgWarmMode === 'full' || (orgLibraryIds.length > 0 && orgWarmCount >= orgLibraryIds.length)) {
      return 'running (all libraries)'
    }
    if (orgWarmCount > 0) {
      return `running (${orgWarmCount}/${orgLibraryIds.length || orgWarmCount} libraries)`
    }
    return 'running'
  })()
  const libraryRunning = projectId ? runningIds.has(projectId) : false
  const vendor = isVendorPath(pathname)
  const tenant = isTenantPath(pathname)

  if (vendor && pathname === '/admin') {
    return (
      <div className="border-t border-slate-100 bg-slate-50/80 px-6 py-2 text-xs text-slate-600">
        <span className="font-medium text-slate-500">Deployment</span>
        <span className="ml-2 text-slate-800">{organizations.length} organization(s)</span>
      </div>
    )
  }

  if (!tenant && !vendor) return null

  return (
    <div className="border-t border-slate-100 bg-slate-50/80 px-6 py-2 text-xs text-slate-600 flex flex-wrap items-center gap-x-4 gap-y-1">
      <span className="font-medium text-slate-500">Context</span>
      {vendor && organizations.length > 0 && (
        <label className="flex items-center gap-1.5">
          <span className="text-slate-500">Active org (for workspace)</span>
          <select
            value={activeOrgId || ''}
            disabled={orgsLoading}
            onChange={(e) => setActiveOrgId(e.target.value).catch(() => {})}
            className="border border-slate-200 rounded px-1.5 py-0.5 bg-white text-slate-800 max-w-[11rem]"
            aria-label="Active organization"
          >
            {organizations.map((org) => (
              <option key={org.id} value={org.id}>
                {org.display_name || org.id}
              </option>
            ))}
          </select>
        </label>
      )}
      {tenant && activeOrg && (
        <span>
          Organization:{' '}
          <span className="text-slate-800 font-medium">{activeOrg.display_name}</span>
          <span className={`ml-1.5 ${orgRunning ? 'text-emerald-700' : 'text-slate-400'}`}>
            ({orgStatusLabel})
          </span>
        </span>
      )}
      {tenant && projectId && libraryLabel && (
        <span>
          Library:{' '}
          <Link
            to={`/app/libraries/${encodeURIComponent(projectId)}/documents`}
            className="text-indigo-600 hover:underline font-medium"
          >
            {libraryLabel}
          </Link>
          <span className={`ml-1.5 ${libraryRunning ? 'text-emerald-700' : 'text-slate-400'}`}>
            ({libraryRunning ? 'running' : 'stopped'})
          </span>
        </span>
      )}
      {tenant && pathname.startsWith('/app/query') && projectId && (
        <Link to={TENANT_ROUTES.search} className="text-indigo-600 hover:underline">
          Change library in {NAV.search}
        </Link>
      )}
      {vendor && (
        <Link to={TENANT_ROUTES.libraries} className="text-indigo-600 hover:underline ml-auto">
          Open tenant workspace
        </Link>
      )}
    </div>
  )
}
