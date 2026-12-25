import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useInferenceStack } from '../context/InferenceStackContext'
import { useOrg } from '../context/OrgContext'
import { useHealth, useWorkspaceStructure } from '../hooks/useApiQuery'
import { listProjects } from '../studio/api'
import { buildProductOnboardingSteps } from '../studio/onboarding-steps'
import { Button } from './ui/button'

const STORAGE_KEY = 'rag-studio-onboarding-dismissed'

export const HomeOnboardingChecklist = () => {
  const navigate = useNavigate()
  const { activeOrgId } = useOrg()
  const onboardingSteps = useMemo(
    () => buildProductOnboardingSteps(activeOrgId),
    [activeOrgId],
  )
  const [dismissed, setDismissed] = useState(() => localStorage.getItem(STORAGE_KEY) === '1')
  const { organizations } = useOrg()
  const { data: health } = useHealth()
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const { cfg } = useInferenceStack()
  const libraries = (structureData?.structure?.nodes || []).filter((n) => n.project_id)
  const { data: projectsData } = useQuery({
    queryKey: ['projects-list', activeOrgId, 'onboarding'],
    queryFn: () => listProjects(activeOrgId),
    enabled: Boolean(activeOrgId),
  })
  const llmSet = Boolean(cfg?.LLM_PROVIDER && cfg?.LLM_MODEL)

  const stepDone = useMemo(() => {
    const hasOrg = organizations.length > 0
    const hasCollections = libraries.length > 0
    const dbReady = health?.db_ready !== false
    const hasIndexed = (projectsData?.projects || []).some((p) => p.has_index)
    return {
      1: hasOrg,
      2: hasCollections,
      3: dbReady,
      4: hasIndexed,
      5: llmSet,
      6: hasCollections && llmSet,
    }
  }, [organizations, activeOrgId, libraries.length, health, llmSet, projectsData])

  if (dismissed) return null

  const allDone = onboardingSteps.every((s) => stepDone[s.id])

  const handleDismiss = () => {
    localStorage.setItem(STORAGE_KEY, '1')
    setDismissed(true)
  }

  return (
    <section
      className="mb-6 border border-slate-200 bg-white rounded-xl p-4"
      aria-labelledby="home-checklist-title"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="home-checklist-title" className="text-sm font-semibold text-slate-900">
            Setup checklist
          </h2>
          <p className="text-xs text-slate-600 mt-1">
            {allDone
              ? 'Core setup steps look complete. Run a search to validate end-to-end.'
              : 'Complete these steps for the active organization.'}
          </p>
        </div>
        <div className="flex gap-2">
          <Button type="button" size="sm" variant="outline" onClick={() => navigate('/onboarding?step=1')}>
            Guided setup
          </Button>
          <button type="button" onClick={handleDismiss} className="text-xs text-slate-500 hover:underline">
            Dismiss
          </button>
        </div>
      </div>
      <ol className="mt-3 space-y-2">
        {onboardingSteps.map((step, index) => {
          const done = stepDone[step.id]
          return (
            <li
              key={step.id}
              className="flex flex-wrap items-center gap-2 text-sm border border-slate-100 rounded-lg px-3 py-2"
            >
              <span className={done ? 'text-emerald-600' : 'text-slate-500'} aria-hidden>
                {done ? '✓' : `${index + 1}.`}
              </span>
              <span className={`flex-1 ${done ? 'text-slate-500 line-through' : 'text-slate-800'}`}>
                {step.label}
              </span>
              <Link to={step.productTo} className="text-xs text-indigo-600 hover:underline">
                Open {step.productLabel}
              </Link>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
