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
import { useOrgRole } from '../../hooks/useOrgRole'
import { useAuth } from '../../context/AuthContext'
import { VisitorOnboarding } from '../../components/VisitorOnboarding'

const recentQuestions = () => {
  const questions = []
  for (let index = 0; index < localStorage.length; index += 1) {
    const key = localStorage.key(index)
    if (!key || !key.startsWith('product-query-')) continue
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
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const { data: projectsData } = useQuery({
    queryKey: ['projects-list', activeOrgId],
    queryFn: () => listProjects(activeOrgId),
    enabled: Boolean(activeOrgId),
  })
  const libraries = (structureData?.structure?.nodes || []).filter((node) => node.project_id)
  const runningIds = new Set(projectsData?.running_project_ids || [])
  const projectById = new Map((projectsData?.projects || []).map((project) => [project.project_id, project]))
  const warmHint =
    deriveWarmState(activeOrg) === 'cold'
      ? 'Cold — first query may load your index'
      : null
  const recent = recentQuestions()

  if (!activeOrg) {
    return <p className="text-sm text-slate-500">No organization selected.</p>
  }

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

      <section className="space-y-2 rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="text-lg font-semibold text-slate-900">{activeOrg.display_name}</h2>
        <div className="flex flex-wrap items-center gap-2">
          <OrgStatusBadges org={activeOrg} />
          {warmHint && <span className="text-xs text-slate-600">{warmHint}</span>}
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
                    ? `${Number(chunks).toLocaleString()} chunks indexed`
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
                <Link to={routes.search} className="text-sm text-indigo-700 hover:underline">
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
