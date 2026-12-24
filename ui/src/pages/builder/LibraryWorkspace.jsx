import { useEffect, useState } from 'react'
import { NavLink, Outlet, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { PageHeader } from '../../components/PageHeader'
import { ProjectStatusBadge } from '../../components/ProjectStatusBadge'
import { useLibrary } from '../../context/LibraryContext'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { useSafeNavigate } from '../../hooks/useSafeNavigate'
import { sanitizeInternalPath } from '../../lib/safe-internal-path'
import { useTenantRoutes } from '../../hooks/useTenantRoutes'
import { useOrgRole } from '../../hooks/useOrgRole'
import { listProjects } from '../../studio/api'
import { LIBRARY_TABS } from '../../studio/copy'
import { studioNavTabClass } from '../../lib/studio-nav-tabs'
import { DuplicateLibraryDialog } from './DuplicateLibraryDialog'

const tabClass = studioNavTabClass

export const LibraryWorkspace = () => {
  const routes = useTenantRoutes()
  const { projectId: routeProjectId, orgId: routeOrgId } = useParams()
  const navigate = useSafeNavigate(routes.libraries)
  const queryClient = useQueryClient()
  const { activeOrgId } = useOrg()
  const { canManageStructure } = useOrgRole(activeOrgId)
  const { setActiveLibrary } = useLibrary()
  const { data: structureData, refetch } = useWorkspaceStructure(activeOrgId)
  const { data: projectsData } = useQuery({
    queryKey: ['projects-list', activeOrgId],
    queryFn: () => listProjects(activeOrgId),
  })
  const [duplicateOpen, setDuplicateOpen] = useState(false)
  const runningIds = new Set(projectsData?.running_project_ids || [])
  const libraries = (structureData?.structure?.nodes || []).filter((n) => n.project_id)
  const selected = libraries.find((l) => l.project_id === routeProjectId)
  const selectedId = routeProjectId || ''

  useEffect(() => {
    if (selectedId && selected) {
      setActiveLibrary(selectedId, selected.display_name)
    }
  }, [selectedId, selected, setActiveLibrary])

  if (!selectedId || !selected) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-3">
          This library is not in organization {routeOrgId || activeOrgId}, or the link is invalid.
        </p>
        <button
          type="button"
          onClick={() => navigate(routes.libraries)}
          className="text-sm text-indigo-600 hover:underline"
        >
          Back to library list
        </button>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title={selected.display_name || selectedId}
        description="Documents, pipeline, and test queries for this library."
        actions={<ProjectStatusBadge status={runningIds.has(selectedId) ? 'running' : 'stopped'} />}
      />
      <div className="flex flex-wrap gap-3 items-center justify-between">
        <div className="flex flex-wrap gap-2 items-center">
          <label className="text-sm text-slate-600">
            <span className="sr-only">Switch library</span>
            <select
              value={selectedId}
              onChange={(e) => {
                const id = e.target.value
                if (!id) {
                  navigate(routes.libraries)
                  return
                }
                const parts = globalThis.location.pathname.split('/')
                const segment = parts.at(-1)
                const tab = ['documents', 'design', 'connect'].includes(segment) ? segment : 'documents'
                navigate(sanitizeInternalPath(routes.libraryTab(id, tab), routes.libraries))
              }}
              className="border border-slate-300 rounded-lg px-2 py-1 text-sm"
            >
              {libraries.map((lib) => (
                <option key={lib.project_id} value={lib.project_id}>
                  {lib.display_name || lib.project_id}
                </option>
              ))}
            </select>
          </label>
          {canManageStructure ? (
            <button
              type="button"
              onClick={() => setDuplicateOpen(true)}
              className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg hover:bg-white text-slate-700"
            >
              Duplicate library
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => navigate(routes.libraries)}
            className="text-sm text-slate-600 hover:text-indigo-600"
          >
            All libraries
          </button>
        </div>
      </div>
      <nav className="flex flex-wrap gap-1 shrink-0" aria-label="Library sections">
        {LIBRARY_TABS.map((tab) => (
          <NavLink key={tab.id} to={routes.libraryTab(selectedId, tab.path)} className={tabClass}>
            {tab.label}
          </NavLink>
        ))}
      </nav>
      <DuplicateLibraryDialog
        open={duplicateOpen}
        sourceProjectId={selectedId}
        sourceDisplayName={selected.display_name}
        onClose={() => setDuplicateOpen(false)}
        onSuccess={(newId) => {
          queryClient.invalidateQueries({ queryKey: ['workspace', 'structure'] })
          refetch()
          navigate(sanitizeInternalPath(routes.libraryDocuments(newId), routes.libraries))
        }}
      />
      <Outlet context={{ displayName: selected.display_name }} />
    </div>
  )
}
