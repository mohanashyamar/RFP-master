import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ProjectStatusBadge } from '../../components/ProjectStatusBadge'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { PageHeader } from '../../components/PageHeader'
import { useTenantRoutes } from '../../hooks/useTenantRoutes'
import { listProjects } from '../../studio/api'
import { NAV } from '../../studio/copy'
import { visibleDefaultTags } from '../studio/structure-floating'
import { useOrgRole } from '../../hooks/useOrgRole'

const collectLibraryTags = (libraries) => {
  const keys = new Set()
  libraries.forEach((lib) => {
    Object.keys(visibleDefaultTags(lib)).forEach((key) => keys.add(key))
  })
  return [...keys].sort((a, b) => a.localeCompare(b))
}

const renderLibrariesBody = (libraries, filteredLibraries, runningIds, routes, canManageStructure) => {
  if (libraries.length === 0) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-6 text-sm text-slate-600 space-y-3">
        <p>
          {canManageStructure
            ? 'No libraries yet. Add a library in Organization structure first.'
            : 'No libraries are available yet. Ask an administrator to add one.'}
        </p>
        {canManageStructure ? (
          <Link
            to={routes.organizationStructure}
            className="inline-flex text-indigo-600 font-medium hover:underline"
          >
            {NAV.manageStructure} →
          </Link>
        ) : null}
      </div>
    )
  }
  if (filteredLibraries.length === 0) {
    return <p className="text-sm text-slate-500">No libraries match your search.</p>
  }
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      {filteredLibraries.map((lib) => {
        const id = lib.project_id
        const label = lib.display_name || id
        const running = runningIds.has(id)
        const tags = visibleDefaultTags(lib)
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
              {Object.keys(tags).length > 0 && (
                <div className="flex flex-wrap gap-1 mt-2">
                  {Object.entries(tags).map(([key, value]) => (
                    <span
                      key={key}
                      className="text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600"
                      title={String(value)}
                    >
                      {key}
                      {value != null && value !== '' && value !== true ? `: ${value}` : ''}
                    </span>
                  ))}
                </div>
              )}
            </Link>
          </li>
        )
      })}
    </ul>
  )
}

export const LibrariesList = () => {
  const routes = useTenantRoutes()
  const { activeOrgId, organizations } = useOrg()
  const { canWrite, canManageStructure } = useOrgRole(activeOrgId)
  const activeOrg = organizations.find((o) => o.id === activeOrgId)
  const { data: structureData, isLoading } = useWorkspaceStructure(activeOrgId)
  const { data: projectsData } = useQuery({
    queryKey: ['projects-list', activeOrgId],
    queryFn: () => listProjects(activeOrgId),
  })
  const [query, setQuery] = useState('')
  const [tagFilter, setTagFilter] = useState('')
  const runningIds = new Set(projectsData?.running_project_ids || [])
  const libraries = (structureData?.structure?.nodes || []).filter((n) => n.project_id)
  const tagKeys = useMemo(() => collectLibraryTags(libraries), [libraries])

  const filteredLibraries = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return libraries.filter((lib) => {
      const id = lib.project_id || ''
      const label = (lib.display_name || id).toLowerCase()
      const matchesQuery = !needle || label.includes(needle) || id.toLowerCase().includes(needle)
      if (!matchesQuery) return false
      if (!tagFilter) return true
      const tags = visibleDefaultTags(lib)
      return Object.hasOwn(tags, tagFilter)
    })
  }, [libraries, query, tagFilter])

  if (isLoading) {
    return <p className="text-sm text-slate-500">Loading libraries…</p>
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Libraries"
        description={
          canWrite
            ? `Libraries for ${activeOrg?.display_name || activeOrgId}. Upload and index files in each library.`
            : `Libraries for ${activeOrg?.display_name || activeOrgId}. Open a library to read its documents.`
        }
      />
      {libraries.length > 0 && (
        <div className="flex flex-col sm:flex-row gap-2">
          <label className="flex-1">
            <span className="sr-only">Search libraries</span>
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search by name or id…"
              className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
            />
          </label>
          {tagKeys.length > 0 && (
            <label className="sm:w-48">
              <span className="sr-only">Filter by tag</span>
              <select
                value={tagFilter}
                onChange={(e) => setTagFilter(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
              >
                <option value="">All tags</option>
                {tagKeys.map((key) => (
                  <option key={key} value={key}>
                    {key}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}
      {renderLibrariesBody(libraries, filteredLibraries, runningIds, routes, canManageStructure)}
    </div>
  )
}
