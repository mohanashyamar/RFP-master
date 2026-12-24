import { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { PageHeader } from '../../components/PageHeader'
import { buildTenantRoutes } from '../../components/navigation/nav-routes'
import { useOrg } from '../../context/OrgContext'
import { useAuth } from '../../context/AuthContext'
import { markOnboardingStep } from '../../lib/onboarding-progress'
import { useOrgRole } from '../../hooks/useOrgRole'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import {
  deleteExplorerDocument,
  fetchExplorerDocuments,
  fetchExplorerFacets,
  getStructure,
} from '../../studio/workspace-api'

const FILTER_FIELDS = [
  { key: 'filter_doc_type', label: 'Document type' },
  { key: 'filter_team', label: 'Team' },
  { key: 'filter_doc_year', label: 'Year' },
  { key: 'filter_corpus_type', label: 'Corpus type' },
  { key: 'filter_business_unit', label: 'Business unit' },
]

const initialFilters = {
  filter_source: '',
  filter_source_query: '',
  filter_doc_type: '',
  filter_team: '',
  filter_doc_year: '',
  filter_corpus_type: '',
  filter_business_unit: '',
  filter_project_id: '',
}

const facetOptions = (facets, field) => facets?.[field] || []

export const TenantDocumentExplorer = () => {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { activeOrgId } = useOrg()
  const { user } = useAuth()
  const { canWrite } = useOrgRole(activeOrgId)

  useEffect(() => {
    markOnboardingStep(user?.user_id, 'documents')
  }, [user?.user_id])
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [removeUpload, setRemoveUpload] = useState(false)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [deleteError, setDeleteError] = useState('')
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const [filters, setFilters] = useState(() => ({
    ...initialFilters,
    filter_project_id: searchParams.get('filter_project_id') || '',
  }))
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(25)
  const [sortBy, setSortBy] = useState('source')
  const [sortOrder, setSortOrder] = useState('asc')
  const structureNodes = structureData?.structure?.nodes || []
  const orgRootId = useMemo(
    () => structureNodes.find((node) => node.type === 'organization')?.id || '',
    [structureNodes],
  )
  const [scopeNodeId, setScopeNodeId] = useState('')
  const filterProjectId = filters.filter_project_id.trim()
  const { data: crossOrgStructure } = useQuery({
    queryKey: ['workspace', 'structure', 'all'],
    queryFn: () => getStructure(undefined),
    enabled: Boolean(filterProjectId),
  })
  const crossOrgNodes = crossOrgStructure?.structure?.nodes || []
  const crossOrgLibrary = useMemo(
    () => crossOrgNodes.find((node) => node.project_id === filterProjectId) || null,
    [crossOrgNodes, filterProjectId],
  )
  useEffect(() => {
    if (!filterProjectId || !crossOrgLibrary) return
    if (crossOrgLibrary.org_id && crossOrgLibrary.org_id !== activeOrgId) {
      const routes = buildTenantRoutes(crossOrgLibrary.org_id)
      navigate(routes.documentsWithProject(filterProjectId), { replace: true })
    }
  }, [filterProjectId, crossOrgLibrary, activeOrgId, navigate])
  useEffect(() => {
    if (orgRootId) {
      setScopeNodeId(orgRootId)
      setPage(1)
    } else {
      setScopeNodeId('')
    }
  }, [activeOrgId, orgRootId])
  useEffect(() => {
    const next = new URLSearchParams(globalThis.window?.location?.search || '')
    if (filters.filter_project_id) {
      next.set('filter_project_id', filters.filter_project_id)
    } else {
      next.delete('filter_project_id')
    }
    setSearchParams(next, { replace: true })
  }, [filters.filter_project_id, setSearchParams])
  const selectedProjectInActiveOrg = useMemo(
    () => structureNodes.some((node) => node.project_id === filterProjectId),
    [structureNodes, filterProjectId],
  )
  const isProjectFilterUnknown = Boolean(filterProjectId) && !crossOrgLibrary
  const isProjectFilterOutOfScope = Boolean(filterProjectId) && !selectedProjectInActiveOrg && Boolean(crossOrgLibrary)
  const isScopeReady = Boolean(activeOrgId) && Boolean(orgRootId) && scopeNodeId === orgRootId
  const isOrgSwitchPending = Boolean(filterProjectId) && Boolean(crossOrgLibrary?.org_id) && crossOrgLibrary.org_id !== activeOrgId
  const canQueryExplorer = isScopeReady && !isOrgSwitchPending && !isProjectFilterUnknown

  const queryParams = {
    scope_node_id: scopeNodeId,
    page,
    page_size: pageSize,
    sort_by: sortBy,
    sort_order: sortOrder,
    ...filters,
  }

  const { data, isLoading, error } = useQuery({
    queryKey: ['documents-explorer', activeOrgId, queryParams],
    queryFn: () => fetchExplorerDocuments({ params: queryParams, orgId: activeOrgId }),
    enabled: canQueryExplorer,
  })

  const { data: facetData } = useQuery({
    queryKey: ['documents-explorer-facets', activeOrgId, scopeNodeId, filters],
    queryFn: () => fetchExplorerFacets({ params: { scope_node_id: scopeNodeId, ...filters }, orgId: activeOrgId }),
    enabled: canQueryExplorer,
  })

  const rows = data?.items || []
  const total = Number(data?.total || 0)
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  const hasOrgCollections = structureNodes.some((node) => node.project_id)
  let emptyStateMessage = 'No indexed documents match these filters.'
  if (isProjectFilterUnknown) {
    emptyStateMessage = `Library "${filterProjectId}" was not found in this workspace.`
  } else if (isProjectFilterOutOfScope) {
    emptyStateMessage = `Library "${filterProjectId}" belongs to a different organization than the current scope.`
  } else if (!hasOrgCollections) {
    emptyStateMessage = 'No libraries exist in this organization scope yet.'
  }
  let statusText = `${total.toLocaleString()} document(s)`
  if (!canQueryExplorer) {
    statusText = 'Preparing organization scope…'
  } else if (isLoading) {
    statusText = 'Loading…'
  }

  const handleDeleteConfirm = async () => {
    if (!deleteTarget || !activeOrgId) return
    setDeleteBusy(true)
    setDeleteError('')
    try {
      await deleteExplorerDocument({
        projectId: deleteTarget.project_id,
        source: deleteTarget.source,
        orgId: activeOrgId,
        removeUpload,
      })
      setDeleteTarget(null)
      setRemoveUpload(false)
      await queryClient.invalidateQueries({ queryKey: ['documents-explorer'] })
      await queryClient.invalidateQueries({ queryKey: ['documents-explorer-facets'] })
    } catch (err) {
      setDeleteError(
        `${err.message || 'Delete failed.'} This workspace may be read-only. Return to Home or ask a question instead.`,
      )
    } finally {
      setDeleteBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="All documents"
        description="Browse indexed documents across libraries in this organization."
      />
      <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
          <label className="text-sm">
            <span className="text-slate-700 font-medium">Library</span>
            <select
              value={filters.filter_project_id}
              onChange={(e) => {
                setFilters((prev) => ({ ...prev, filter_project_id: e.target.value }))
                setPage(1)
              }}
              className="mt-1 w-full border border-slate-300 rounded-lg px-2 py-1.5"
            >
              <option value="">All libraries</option>
              {facetOptions(facetData?.facets, 'project_id').map((item) => (
                <option key={item.value} value={item.value}>
                  {item.value} ({item.count})
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            <span className="text-slate-700 font-medium">Source contains</span>
            <input
              type="text"
              value={filters.filter_source_query}
              onChange={(e) => {
                setFilters((prev) => ({ ...prev, filter_source_query: e.target.value }))
                setPage(1)
              }}
              placeholder="file name"
              className="mt-1 w-full border border-slate-300 rounded-lg px-2 py-1.5"
            />
          </label>
          <label className="text-sm">
            <span className="text-slate-700 font-medium">Sort</span>
            <div className="mt-1 grid grid-cols-2 gap-1">
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                className="border border-slate-300 rounded-lg px-2 py-1.5"
              >
                <option value="source">Source</option>
                <option value="project_id">Library</option>
                <option value="doc_type">Type</option>
                <option value="doc_year">Year</option>
                <option value="chunk_count">Chunks</option>
              </select>
              <select
                value={sortOrder}
                onChange={(e) => setSortOrder(e.target.value)}
                className="border border-slate-300 rounded-lg px-2 py-1.5"
              >
                <option value="asc">Asc</option>
                <option value="desc">Desc</option>
              </select>
            </div>
          </label>
          {FILTER_FIELDS.map((field) => (
            <label key={field.key} className="text-sm">
              <span className="text-slate-700 font-medium">{field.label}</span>
              <select
                value={filters[field.key]}
                onChange={(e) => {
                  setFilters((prev) => ({ ...prev, [field.key]: e.target.value }))
                  setPage(1)
                }}
                className="mt-1 w-full border border-slate-300 rounded-lg px-2 py-1.5"
              >
                <option value="">Any</option>
                {facetOptions(facetData?.facets, field.key.replace('filter_', '')).map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.value} ({item.count})
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
      </div>
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="px-4 py-2 border-b border-slate-200 text-sm text-slate-600">
          {statusText}
        </div>
        {error && (
          <p className="m-4 text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3">
            {error.message}
          </p>
        )}
        {!error && rows.length === 0 && !isLoading && canQueryExplorer && (
          <div className="m-4 space-y-2">
            <p className="text-sm text-slate-600">{emptyStateMessage}</p>
            {activeOrgId ? (
              <Link
                to={buildTenantRoutes(activeOrgId).search}
                className="inline-block text-sm font-medium text-indigo-700 hover:underline"
              >
                Ask a question
              </Link>
            ) : null}
          </div>
        )}
        {rows.length > 0 && (
          <div className="overflow-auto">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 border-b border-slate-200">
                <tr>
                  <th className="text-left px-3 py-2">Source</th>
                  <th className="text-left px-3 py-2">Library</th>
                  <th className="text-left px-3 py-2">Type</th>
                  <th className="text-left px-3 py-2">Team</th>
                  <th className="text-left px-3 py-2">Year</th>
                  <th className="text-right px-3 py-2">Chunks</th>
                  <th className="text-right px-3 py-2">Actions</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={`${row.project_id}:${row.source}`} className="border-b border-slate-100">
                    <td className="px-3 py-2 text-slate-700">{row.source}</td>
                    <td className="px-3 py-2">{row.project_display_name || row.project_id}</td>
                    <td className="px-3 py-2">{row.doc_type || '—'}</td>
                    <td className="px-3 py-2">{row.team || '—'}</td>
                    <td className="px-3 py-2">{row.doc_year || '—'}</td>
                    <td className="px-3 py-2 text-right">{Number(row.chunk_count || 0).toLocaleString()}</td>
                    <td className="px-3 py-2 text-right">
                      {canWrite ? (
                        <button
                          type="button"
                          onClick={() => {
                            setDeleteError('')
                            setRemoveUpload(false)
                            setDeleteTarget(row)
                          }}
                          className="text-red-700 hover:underline text-xs font-medium"
                        >
                          Delete
                        </button>
                      ) : (
                        <span className="text-xs text-slate-500">Read-only</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <div className="flex items-center justify-between text-sm text-slate-600">
        <div>
          Page {page} of {pageCount}
        </div>
        <div className="flex items-center gap-2">
          <label className="inline-flex items-center gap-1">
            <span>Rows</span>
            <select
              value={pageSize}
              onChange={(e) => {
                setPageSize(Number(e.target.value))
                setPage(1)
              }}
              className="border border-slate-300 rounded-lg px-1.5 py-1"
            >
              <option value={25}>25</option>
              <option value={50}>50</option>
              <option value={100}>100</option>
            </select>
          </label>
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((prev) => Math.max(1, prev - 1))}
            className="px-2 py-1 border border-slate-300 rounded disabled:opacity-50"
          >
            Prev
          </button>
          <button
            type="button"
            disabled={page >= pageCount}
            onClick={() => setPage((prev) => prev + 1)}
            className="px-2 py-1 border border-slate-300 rounded disabled:opacity-50"
          >
            Next
          </button>
        </div>
      </div>
      {deleteError && (
        <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3">
          {deleteError}
        </p>
      )}
      {deleteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
          <div className="bg-white rounded-xl shadow-xl p-6 max-w-md w-full mx-4 space-y-4">
            <p className="text-sm text-slate-700">
              Remove <span className="font-medium">{deleteTarget.source}</span> from the search index?
              This deletes {Number(deleteTarget.chunk_count || 0).toLocaleString()} chunk(s) for library{' '}
              {deleteTarget.project_display_name || deleteTarget.project_id}.
            </p>
            <label className="flex items-start gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={removeUpload}
                onChange={(e) => setRemoveUpload(e.target.checked)}
                className="mt-0.5"
              />
              <span>Also delete the uploaded file from the library uploads folder (if present).</span>
            </label>
            <div className="flex justify-end gap-3">
              <button
                type="button"
                disabled={deleteBusy}
                onClick={() => {
                  setDeleteTarget(null)
                  setRemoveUpload(false)
                }}
                className="px-4 py-2 text-sm text-slate-600 border border-slate-200 rounded-lg disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleteBusy}
                onClick={handleDeleteConfirm}
                className="px-4 py-2 text-sm font-medium text-white bg-red-600 hover:bg-red-700 rounded-lg disabled:opacity-50"
              >
                {deleteBusy ? 'Deleting…' : 'Delete from index'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
