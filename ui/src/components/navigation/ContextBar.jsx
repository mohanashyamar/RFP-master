import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useOrg } from '../../context/OrgContext'
import { useLibrary } from '../../context/LibraryContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { useQuery } from '@tanstack/react-query'
import { listProjects } from '../../studio/api'
import { orgContextStatusLabel } from '../../lib/org-status'
import { isVendorPath, isTenantPath } from '../../lib/product-mode'
import { buildTenantRoutes, parseLibraryProjectId } from './nav-routes'

export const ContextBar = () => {
  const { pathname } = useLocation()
  const { organizations, activeOrgId, setActiveOrgId, isLoading: orgsLoading } = useOrg()
  const routes = buildTenantRoutes(activeOrgId)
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
  const orgStatusLabel = orgContextStatusLabel(
    activeOrgRecord,
    orgWarmCount,
    orgLibraryIds.length,
  )
  let orgStatusClass = 'text-slate-500'
  if (orgStatusLabel.startsWith('blocked') || orgStatusLabel === 'error') {
    orgStatusClass = 'text-red-600'
  } else if (orgStatusLabel.startsWith('warm')) {
    orgStatusClass = 'text-emerald-700'
  }
  const libraryRunning = projectId ? runningIds.has(projectId) : false
  const vendor = isVendorPath(pathname)
  const tenant = isTenantPath(pathname)
  const [orgSwitchError, setOrgSwitchError] = useState('')
  const tenantHomeLink = activeOrgId ? routes.home : buildTenantRoutes(organizations[0]?.id || '').home

  if (vendor && pathname === '/admin') {
    return (
      <div className="border-t border-slate-100 bg-slate-50/80 px-6 py-2 text-xs text-slate-600 flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="font-medium text-slate-500">Deployment</span>
        <span className="text-slate-800">{organizations.length} organization(s)</span>
        {organizations.length > 0 && (
          <Link to={tenantHomeLink} className="text-indigo-600 hover:underline ml-auto">
            Open tenant workspace
          </Link>
        )}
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
      {tenant && organizations.length > 1 && (
        <label className="flex items-center gap-1.5">
          <span className="text-slate-500">Organization</span>
          <select
            value={activeOrgId || ''}
            disabled={orgsLoading}
            onChange={(e) => {
              setOrgSwitchError('')
              setActiveOrgId(e.target.value).catch((err) => {
                setOrgSwitchError(err?.message || 'Could not switch organization')
              })
            }}
            className="border border-slate-200 rounded px-1.5 py-0.5 bg-white text-slate-800 max-w-[11rem]"
            aria-label="Switch organization"
          >
            {organizations.map((org) => (
              <option key={org.id} value={org.id}>
                {org.display_name || org.id}
              </option>
            ))}
          </select>
        </label>
      )}
      {orgSwitchError && (
        <span className="text-red-600" role="alert">{orgSwitchError}</span>
      )}
      {tenant && activeOrg && organizations.length <= 1 && (
        <span>
          Organization:{' '}
          <span className="text-slate-800 font-medium">{activeOrg.display_name}</span>
          <span className={`ml-1.5 ${orgStatusClass}`} title="Cold orgs remain queryable; first query may be slower">
            ({orgStatusLabel})
          </span>
        </span>
      )}
      {tenant && projectId && libraryLabel && (
        <span>
          Library:{' '}
          <Link
            to={routes.libraryDocuments(projectId)}
            className="text-indigo-600 hover:underline font-medium"
          >
            {libraryLabel}
          </Link>
          <span className={`ml-1.5 ${libraryRunning ? 'text-emerald-700' : 'text-slate-500'}`}>
            ({libraryRunning ? 'warm' : 'cold'})
          </span>
        </span>
      )}
      {tenant && pathname.includes('/query') && projectId && (
        <Link to={routes.libraries} className="text-indigo-600 hover:underline">
          Change library
        </Link>
      )}
      {vendor && (
        <Link to={tenantHomeLink} className="text-indigo-600 hover:underline ml-auto">
          Open tenant workspace
        </Link>
      )}
    </div>
  )
}
