import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { buildProductOnboardingSteps } from '../studio/onboarding-steps'
import { useOrg } from '../context/OrgContext'
import { Button } from './ui/button'

const STORAGE_KEY = 'rag-studio-onboarding-dismissed'

export const ProductOnboarding = () => {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const { activeOrgId } = useOrg()
  const [open, setOpen] = useState(() => localStorage.getItem(STORAGE_KEY) !== '1')
  const onboardingSteps = buildProductOnboardingSteps(activeOrgId || '')

  if (!open || pathname.startsWith('/onboarding')) return null

  const handleDismiss = () => {
    localStorage.setItem(STORAGE_KEY, '1')
    setOpen(false)
  }

  const handleStartWizard = () => {
    navigate('/onboarding?step=1')
  }

  return (
    <section
      className="mb-6 border border-indigo-200 bg-indigo-50/80 rounded-xl p-4"
      aria-labelledby="onboarding-title"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="onboarding-title" className="text-sm font-semibold text-indigo-900">
            Getting started
          </h2>
          <p className="text-xs text-indigo-800 mt-1">
            Follow these steps to go from platform setup to your first search. Use the guided wizard or jump to a screen.
          </p>
        </div>
        <div className="flex flex-wrap gap-2 items-center">
          <Button type="button" size="sm" onClick={handleStartWizard}>
            Start guided setup
          </Button>
          <button
            type="button"
            onClick={handleDismiss}
            className="text-xs text-indigo-700 hover:underline"
          >
            Dismiss
          </button>
        </div>
      </div>
      <ol className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {onboardingSteps.map((step, index) => (
          <li
            key={step.id}
            className="flex flex-col gap-2 text-xs text-indigo-950 bg-white/70 border border-indigo-100 rounded-lg px-3 py-2"
          >
            <div className="flex gap-2">
              <span className="font-semibold text-indigo-600 flex-shrink-0">{index + 1}.</span>
              <span className="flex-1">
                <button
                  type="button"
                  onClick={() => navigate(step.wizardTo)}
                  className="font-medium text-left hover:text-indigo-700 underline-offset-2 hover:underline"
                >
                  {step.label}
                </button>
                {step.hint && (
                  <span className="block text-indigo-700 mt-0.5">{step.hint}</span>
                )}
              </span>
            </div>
            <Link
              to={step.productTo}
              className="text-indigo-600 hover:underline self-start"
            >
              Open {step.productLabel} →
            </Link>
          </li>
        ))}
      </ol>
    </section>
  )
}
