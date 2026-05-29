import { useEffect, useState } from 'react'
import { NavLink, Outlet, useNavigate, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ProjectStatusBadge } from '../../components/ProjectStatusBadge'
import { useLibrary } from '../../context/LibraryContext'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { listProjects } from '../../studio/api'
import { TENANT_ROUTES } from '../../components/navigation/nav-routes'
import { LIBRARY_TABS } from '../../studio/copy'
import { DuplicateLibraryDialog } from './DuplicateLibraryDialog'

const tabClass = ({ isActive }) =>
  `px-3 py-1.5 text-sm rounded-lg ${
    isActive ? 'bg-indigo-600 text-white' : 'bg-slate-200 text-slate-700 hover:bg-slate-300'
  }`

export const LibraryWorkspace = () => {
  const { projectId: routeProjectId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { activeOrgId } = useOrg()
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
          This library is not in the active organization, or the link is invalid.
        </p>
        <button
          type="button"
          onClick={() => navigate(TENANT_ROUTES.libraries)}
          className="text-sm text-indigo-600 hover:underline"
        >
          Back to library list
        </button>
      </div>
    )
  }

  const base = `/app/libraries/${encodeURIComponent(selectedId)}`

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-3 items-center justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-lg font-semibold text-slate-900">
            {selected.display_name || selectedId}
          </h2>
          <ProjectStatusBadge status={runningIds.has(selectedId) ? 'running' : 'stopped'} />
        </div>
        <div className="flex flex-wrap gap-2 items-center">
          <label className="text-sm text-slate-600">
            <span className="sr-only">Switch library</span>
            <select
              value={selectedId}
              onChange={(e) => {
                const id = e.target.value
                if (!id) {
                  navigate(TENANT_ROUTES.libraries)
                  return
                }
                const parts = globalThis.location.pathname.split('/')
                const segment = parts[parts.length - 1]
                const tab = ['documents', 'design', 'connect'].includes(segment) ? segment : 'documents'
                navigate(`/app/libraries/${encodeURIComponent(id)}/${tab}`)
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
          <button
            type="button"
            onClick={() => setDuplicateOpen(true)}
            className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg hover:bg-white text-slate-700"
          >
            Duplicate library
          </button>
          <button
            type="button"
            onClick={() => navigate(TENANT_ROUTES.libraries)}
            className="text-sm text-slate-600 hover:text-indigo-600"
          >
            All libraries
          </button>
        </div>
      </div>
      <nav className="flex flex-wrap gap-2" aria-label="Library sections">
        {LIBRARY_TABS.map((tab) => (
          <NavLink key={tab.id} to={`${base}/${tab.path}`} className={tabClass}>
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
          navigate(`/app/libraries/${encodeURIComponent(newId)}/documents`)
        }}
      />
      <Outlet context={{ displayName: selected.display_name }} />
    </div>
  )
}
