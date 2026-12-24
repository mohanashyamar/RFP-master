import PropTypes from 'prop-types'
import { Link } from 'react-router-dom'

const SAMPLE_QUESTION = 'What are Lumen Sample Company support hours?'

export const VisitorOnboarding = ({ documentsTo, askTo }) => (
  <section
    className="rounded-xl border border-indigo-100 bg-indigo-50/70 p-5 space-y-4"
    aria-labelledby="visitor-onboarding-title"
  >
    <div>
      <h2 id="visitor-onboarding-title" className="text-lg font-semibold text-slate-900">
        Try the sample workspace
      </h2>
      <p className="mt-1 text-sm text-slate-700">
        This demo is read-only and uses synthetic sample documents. Follow these three steps.
      </p>
    </div>
    <ol className="space-y-3">
      <li className="rounded-lg border border-white bg-white px-4 py-3">
        <p className="text-sm font-medium text-slate-900">1. See the sample documents</p>
        <p className="mt-1 text-sm text-slate-600">
          Open the sample handbook and confirm the files are already indexed.
        </p>
        <Link to={documentsTo} className="mt-2 inline-block text-sm font-medium text-indigo-700 hover:underline">
          Open sample documents
        </Link>
      </li>
      <li className="rounded-lg border border-white bg-white px-4 py-3">
        <p className="text-sm font-medium text-slate-900">2. Ask a question</p>
        <p className="mt-1 text-sm text-slate-600">
          Ask about the sample company, then generate an answer.
        </p>
        <Link
          to={`${askTo}?q=${encodeURIComponent(SAMPLE_QUESTION)}`}
          className="mt-2 inline-block text-sm font-medium text-indigo-700 hover:underline"
        >
          Ask a sample question
        </Link>
      </li>
      <li className="rounded-lg border border-white bg-white px-4 py-3">
        <p className="text-sm font-medium text-slate-900">3. Open a citation</p>
        <p className="mt-1 text-sm text-slate-600">
          After the answer appears, select a cited source to open the matching passage.
        </p>
      </li>
    </ol>
  </section>
)

VisitorOnboarding.propTypes = {
  documentsTo: PropTypes.string.isRequired,
  askTo: PropTypes.string.isRequired,
}
