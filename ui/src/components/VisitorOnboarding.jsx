import { APP_NAME } from '../lib/product-brand'
import PropTypes from 'prop-types'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  onboardingCompletedCount,
  readOnboardingProgress,
  writeOnboardingProgress,
} from '../lib/onboarding-progress'

const SAMPLE_QUESTION = 'What are Lumen Sample Company support hours?'

const VISITOR_STEPS = [
  {
    id: 'documents',
    title: 'See the sample documents',
    detail: 'Open the sample handbook and confirm the files are already indexed.',
    action: 'Open sample documents',
  },
  {
    id: 'ask',
    title: 'Ask a question',
    detail: 'Ask about the sample company, then generate an answer.',
    action: 'Ask a sample question',
  },
  {
    id: 'citation',
    title: 'Open a citation',
    detail: 'After the answer appears, select a cited source to open the matching passage.',
    action: '',
  },
]

const MEMBER_STEPS = [
  {
    id: 'documents',
    title: 'Open a library',
    detail: 'Choose a library and confirm its documents are indexed.',
    action: 'Open documents',
  },
  {
    id: 'ask',
    title: 'Ask a question',
    detail: 'Ask in plain language, then generate an answer from those documents.',
    action: 'Ask a question',
  },
  {
    id: 'citation',
    title: 'Open a citation',
    detail: 'After the answer appears, select a cited source to open the matching passage.',
    action: '',
  },
]

export const VisitorOnboarding = ({ documentsTo, askTo, userId, audience = 'visitor' }) => {
  const [progress, setProgress] = useState(() => readOnboardingProgress(userId))
  const [tourStep, setTourStep] = useState(0)
  const completed = onboardingCompletedCount(progress)
  const visitor = audience === 'visitor'
  const steps = visitor ? VISITOR_STEPS : MEMBER_STEPS
  const tourOpen = !progress.tourDismissed

  if (progress.dismissed) {
    return (
      <section className="rounded-xl border border-slate-200 bg-white p-4">
        <p className="text-sm text-slate-700">The getting-started guide is hidden.</p>
        <button
          type="button"
          className="mt-2 text-sm font-medium text-indigo-700 hover:underline"
          onClick={() => setProgress(writeOnboardingProgress(userId, { dismissed: false }))}
        >
          Show the guide again
        </button>
      </section>
    )
  }

  return (
    <section
      className="space-y-4 rounded-xl border border-indigo-100 bg-indigo-50/70 p-5"
      aria-labelledby="visitor-onboarding-title"
    >
      {tourOpen ? (
        <div
          role="dialog"
          aria-modal="false"
          aria-labelledby="product-tour-title"
          className="rounded-lg border border-indigo-200 bg-white p-4"
        >
          <h3 id="product-tour-title" className="text-sm font-semibold text-slate-900">
            Quick tour, step {tourStep + 1} of 3
          </h3>
          <p className="mt-1 text-sm text-slate-700">
            {tourStep === 0 && (visitor
              ? 'Start with the sample documents. They are already indexed.'
              : 'Start with a library. Open its documents to see what is indexed.')}
            {tourStep === 1 && 'Ask a question in plain language. The answer uses those documents.'}
            {tourStep === 2 && 'Open a citation to read the passage behind the answer.'}
          </p>
          <div className="mt-3 flex flex-wrap gap-3">
            {tourStep < 2 ? (
              <button
                type="button"
                className="text-sm font-medium text-indigo-700 hover:underline"
                onClick={() => setTourStep((step) => step + 1)}
              >
                Next
              </button>
            ) : null}
            <button
              type="button"
              className="text-sm font-medium text-slate-700 hover:underline"
              onClick={() => setProgress(writeOnboardingProgress(userId, { tourDismissed: true }))}
            >
              Skip tour
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          className="text-sm font-medium text-indigo-700 hover:underline"
          onClick={() => {
            setTourStep(0)
            setProgress(writeOnboardingProgress(userId, { tourDismissed: false }))
          }}
        >
          Replay tour
        </button>
      )}
      <div>
        <h2 id="visitor-onboarding-title" className="text-lg font-semibold text-slate-900">
          {visitor ? 'Welcome. Try the sample workspace' : 'Get started'}
        </h2>
        <p className="mt-1 text-sm text-slate-700">
          {visitor
            ? `${APP_NAME} answers questions from indexed documents and cites the passage it used. This demo is read-only and uses synthetic sample documents.`
            : 'Open a library, ask a question, and open a citation to see where the answer came from.'}
        </p>
        <p className="mt-2 text-sm font-medium text-slate-800" aria-live="polite">
          {completed} of 3 steps complete
        </p>
      </div>
      <ol className="space-y-3">
        {steps.map((step, index) => {
          const done = Boolean(progress[step.id])
          const askHref = visitor ? `${askTo}?q=${encodeURIComponent(SAMPLE_QUESTION)}` : askTo
          const href = step.id === 'documents' ? documentsTo : askHref
          return (
            <li key={step.id} className="rounded-lg border border-white bg-white px-4 py-3">
              <p className="text-sm font-medium text-slate-900">
                {index + 1}. {step.title}
                {done ? <span className="ml-2 text-emerald-700">Done</span> : null}
              </p>
              <p className="mt-1 text-sm text-slate-600">{step.detail}</p>
              {step.action ? (
                <Link to={href} className="mt-2 inline-block text-sm font-medium text-indigo-700 hover:underline">
                  {step.action}
                </Link>
              ) : null}
            </li>
          )
        })}
      </ol>
      <button
        type="button"
        className="text-sm font-medium text-slate-700 hover:underline"
        onClick={() => setProgress(writeOnboardingProgress(userId, { dismissed: true }))}
      >
        Skip for now
      </button>
    </section>
  )
}

VisitorOnboarding.propTypes = {
  documentsTo: PropTypes.string.isRequired,
  askTo: PropTypes.string.isRequired,
  userId: PropTypes.string,
  audience: PropTypes.oneOf(['visitor', 'member']),
}
