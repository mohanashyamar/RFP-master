import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { HomeOnboardingChecklist } from '../../components/HomeOnboardingChecklist'
import { OrgStatusBadges } from '../../components/OrgStatusBadges'
import { PageHeader } from '../../components/PageHeader'
import { useTenantRoutes } from '../../hooks/useTenantRoutes'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { deriveWarmState } from '../../lib/org-status'
import { listProjects } from '../../studio/api'
import { fetchOrganizationStats } from '../../studio/workspace-api'
import { useOrgRole } from '../../hooks/useOrgRole'
import { useAuth } from '../../context/AuthContext'
import { VisitorOnboarding } from '../../components/VisitorOnboarding'

const recentQuestions = (allowedScopeIds) => {
  if (!allowedScopeIds || allowedScopeIds.size === 0) {
    return []
  }
  const allowedKeys = new Set([...allowedScopeIds].map((id) => `product-query-${id}`))
  const questions = []
  for (let index = 0; index < localStorage.length; index += 1) {
    const key = localStorage.key(index)
    if (!key || !key.startsWith('product-query-')) continue
    if (!allowedKeys.has(key)) continue
    try {
      const parsed = JSON.parse(localStorage.getItem(key) || '[]')
      if (Array.isArray(parsed)) {
        parsed.forEach((item) => {
          if (typeof item === 'string' && item.trim()) questions.push(item.trim())
        })
      }
    } catch {
      // Ignore unreadable history entries.
    }
  }
  return [...new Set(questions)].slice(0, 5)
}

export const TenantHomePage = () => {
  const routes = useTenantRoutes()
  const { organizations, activeOrgId } = useOrg()
  const { canManageStructure } = useOrgRole(activeOrgId)
  const { user } = useAuth()
  const isTrial = Boolean(user?.is_trial)
  const activeOrg = organizations.find((org) => org.id === activeOrgId)
  const {
    data: structureData,
    isError: isStructureError,
    error: structureError,
  } = useWorkspaceStructure(activeOrgId)
  const {
    data: projectsData,
    isError: isProjectsError,
    error: projectsError,
  } = useQuery({
    queryKey: ['projects-list', activeOrgId],
    queryFn: () => listProjects(activeOrgId),
    enabled: Boolean(activeOrgId),
  })
  const { data: orgStats } = useQuery({
    queryKey: ['org-stats', activeOrgId],
    queryFn: () => fetchOrganizationStats(activeOrgId),
    enabled: Boolean(activeOrgId),
  })
  const libraries = (structureData?.structure?.nodes || []).filter((node) => node.project_id)
  const runningIds = new Set(projectsData?.running_project_ids || [])
  const projectById = new Map((projectsData?.projects || []).map((project) => [project.project_id, project]))
  const warmHint =
    deriveWarmState(activeOrg) === 'cold'
      ? 'Cold — first query may load your index'
      : null
  const orgScopeIds = new Set(
    (structureData?.structure?.nodes || [])
      .flatMap((node) => [node.id, node.project_id])
      .filter(Boolean),
  )
  const recent = recentQuestions(orgScopeIds)
  const loadError = isStructureError
    ? structureError?.message || 'Unable to load organization workspace structure.'
    : isProjectsError
      ? projectsError?.message || 'Unable to load library index status.'
      : null

  if (!activeOrg) {
    return <p className="text-sm text-slate-500">No organization selected.</p>
  }

  const totalChunks = typeof orgStats?.chunk_count === 'number' ? orgStats.chunk_count : null
  const chunkQuota = typeof orgStats?.chunk_quota === 'number' && orgStats.chunk_quota > 0 ? orgStats.chunk_quota : null
  const quotaPct = typeof orgStats?.quota_utilization_pct === 'number' ? orgStats.quota_utilization_pct : null

  return (
    <div className="space-y-6">
      <PageHeader
        title="Home"
        description={
          isTrial || !canManageStructure
            ? 'Libraries and recent questions.'
            : 'Libraries, setup, and recent questions.'
        }
        actions={
          <Link
            to={routes.search}
            className="rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-700"
          >
            Ask a question
          </Link>
        }
      />

      {loadError ? (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {loadError}
        </div>
      ) : null}

      <section className="space-y-2 rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="text-lg font-semibold text-slate-900">{activeOrg.display_name}</h2>
        <div className="flex flex-wrap items-center gap-2">
          <OrgStatusBadges org={activeOrg} />
          {warmHint && <span className="text-xs text-slate-600">{warmHint}</span>}
          {totalChunks !== null ? (
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
              {totalChunks.toLocaleString()} {totalChunks === 1 ? 'chunk' : 'chunks'}
              {chunkQuota !== null
                ? ` / ${chunkQuota.toLocaleString()} quota${quotaPct !== null ? ` (${quotaPct}%)` : ''}`
                : ' indexed'}
            </span>
          ) : null}
        </div>
      </section>

      {isTrial ? (
        <VisitorOnboarding
          documentsTo={libraries[0]?.project_id ? routes.libraryDocuments(libraries[0].project_id) : routes.documents}
          askTo={routes.search}
          userId={user?.user_id}
        />
      ) : canManageStructure ? (
        <HomeOnboardingChecklist />
      ) : (
        <VisitorOnboarding
          documentsTo={libraries[0]?.project_id ? routes.libraryDocuments(libraries[0].project_id) : routes.documents}
          askTo={routes.search}
          userId={user?.user_id}
          audience="member"
        />
      )}

      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="text-sm font-medium text-slate-800">Library status</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {libraries.map((node) => {
            const pid = node.project_id
            const summary = projectById.get(pid)
            const warm = runningIds.has(pid)
            const chunks = summary?.indexed_chunks ?? 0
            return (
              <div key={node.id} className="flex flex-col gap-2 rounded-lg border border-slate-200 p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium text-slate-800">{node.display_name}</span>
                  <span className={`text-xs ${warm ? 'text-emerald-700' : 'text-slate-600'}`}>
                    {warm ? 'Warm' : 'Cold'}
                  </span>
                </div>
                <p className="text-xs text-slate-600">
                  {summary?.has_index
                    ? `${Number(chunks).toLocaleString()} ${Number(chunks) === 1 ? 'chunk' : 'chunks'} indexed`
                    : 'Not indexed yet'}
                </p>
                <Link
                  to={routes.libraryDocuments(pid)}
                  className="mt-auto text-xs font-medium text-indigo-700 hover:underline"
                >
                  Open library →
                </Link>
              </div>
            )
          })}
          {canManageStructure && (
            <Link
              to={routes.libraries}
              className="flex min-h-[6rem] items-center justify-center rounded-lg border border-dashed border-slate-300 p-3 text-sm text-indigo-700 hover:bg-slate-50"
            >
              + New library
            </Link>
          )}
        </div>
        {libraries.length === 0 && !canManageStructure ? (
          <p className="text-sm text-slate-600">
            No libraries are available yet. Ask an administrator to add one, then return here.
          </p>
        ) : null}
      </section>

      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="text-sm font-medium text-slate-800">Recent activity</h2>
        {recent.length === 0 ? (
          <p className="text-sm text-slate-600">
            Questions you ask in this browser will show up here.{' '}
            <Link to={routes.search} className="font-medium text-indigo-700 hover:underline">
              Ask a question
            </Link>
          </p>
        ) : (
          <ul className="space-y-2">
            {recent.map((question) => (
              <li key={question}>
                <Link
                  to={`${routes.search}?q=${encodeURIComponent(question)}`}
                  className="text-sm text-indigo-700 hover:underline"
                >
                  {question}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
