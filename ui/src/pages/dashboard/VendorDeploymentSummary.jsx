import PropTypes from 'prop-types'
import { Link } from 'react-router-dom'
import { useOrg } from '../../context/OrgContext'
import { VENDOR_ROUTES } from '../../components/navigation/nav-routes'
import { StackUrlsCard } from './StackUrlsCard'

const TONE_CLASSES = {
  neutral: 'text-slate-900',
  ok: 'text-emerald-700',
  warn: 'text-amber-700',
  bad: 'text-red-600',
}

function SummaryMetric({ label, value, tone = 'neutral' }) {
  const toneClass = TONE_CLASSES[tone] ?? TONE_CLASSES.neutral
  return (
    <div className="min-w-0">
      <p className="text-xs text-slate-500 font-medium uppercase tracking-wide">{label}</p>
      <p className={`text-sm font-semibold mt-1 ${toneClass}`}>{value}</p>
    </div>
  )
}

SummaryMetric.propTypes = {
  label: PropTypes.string.isRequired,
  value: PropTypes.string.isRequired,
  tone: PropTypes.oneOf(['neutral', 'ok', 'warn', 'bad']),
}

export const VendorDeploymentSummary = ({ apiReachable, loading, llmConfigured }) => {
  const { organizations, runningOrgIds } = useOrg()
  const orgCount = organizations.length
  const runningCount = runningOrgIds.length
  const totalChunks = organizations.reduce((sum, org) => sum + (org.chunk_count ?? 0), 0)
  const chunksLabel = loading && orgCount === 0 ? '—' : totalChunks.toLocaleString()

  return (
    <div className="space-y-4">
    <section
      className="bg-white border border-slate-200 rounded-xl p-5"
      aria-label="Deployment summary"
    >
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4">
        <SummaryMetric
          label="API"
          value={apiReachable ? 'Reachable' : 'Unreachable'}
          tone={apiReachable ? 'ok' : 'bad'}
        />
        <SummaryMetric
          label="Organizations"
          value={loading && orgCount === 0 ? '—' : String(orgCount)}
        />
        <SummaryMetric
          label="Running"
          value={
            orgCount === 0
              ? '—'
              : `${runningCount} of ${orgCount}`
          }
          tone={orgCount > 0 && runningCount === 0 ? 'warn' : 'neutral'}
        />
        <SummaryMetric label="Indexed chunks" value={chunksLabel} />
        <div className="min-w-0">
          <p className="text-xs text-slate-500 font-medium uppercase tracking-wide">
            Default LLM
          </p>
          {llmConfigured ? (
            <p className="text-sm font-semibold mt-1 text-emerald-700">Configured</p>
          ) : (
            <p className="text-sm mt-1">
              <Link
                to={VENDOR_ROUTES.platform}
                className="font-semibold text-indigo-600 hover:text-indigo-800 hover:underline"
              >
                Set in Platform settings
              </Link>
            </p>
          )}
        </div>
      </div>
    </section>
    <StackUrlsCard />
    </div>
  )
}

VendorDeploymentSummary.propTypes = {
  apiReachable: PropTypes.bool.isRequired,
  loading: PropTypes.bool,
  llmConfigured: PropTypes.bool.isRequired,
}
