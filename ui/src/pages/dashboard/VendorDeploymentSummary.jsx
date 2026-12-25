import PropTypes from 'prop-types'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useOrg } from '../../context/OrgContext'
import { VENDOR_ROUTES } from '../../components/navigation/nav-routes'
import { fetchCapabilities } from '../../studio/api'
import { showDevInference } from '../../lib/product-mode'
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
  const { organizations } = useOrg()
  const { data: capabilities } = useQuery({
    queryKey: ['environment', 'capabilities'],
    queryFn: fetchCapabilities,
    staleTime: 60_000,
  })
  const orgCount = organizations.length
  const queryableCount = organizations.filter((o) => o.query_allowed !== false).length
  const totalWarmSlots = organizations.reduce((sum, org) => sum + (org.warmed_count ?? 0), 0)
  const cacheMax = capabilities?.manager_cache_max ?? 3
  const cacheTone = totalWarmSlots >= cacheMax ? 'warn' : 'neutral'
  let queryableTone = 'neutral'
  if (orgCount > 0 && queryableCount < orgCount) {
    queryableTone = 'warn'
  } else if (orgCount > 0) {
    queryableTone = 'ok'
  }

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
            label="Tenants"
            value={loading && orgCount === 0 ? '—' : String(orgCount)}
          />
          <SummaryMetric
            label="Queryable"
            value={orgCount === 0 ? '—' : `${queryableCount} of ${orgCount}`}
            tone={queryableTone}
          />
          <SummaryMetric
            label="Cache"
            value={orgCount === 0 ? '—' : `${totalWarmSlots}/${cacheMax} slots`}
            tone={cacheTone}
          />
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
      {showDevInference ? <StackUrlsCard /> : null}
    </div>
  )
}

VendorDeploymentSummary.propTypes = {
  apiReachable: PropTypes.bool.isRequired,
  loading: PropTypes.bool,
  llmConfigured: PropTypes.bool.isRequired,
}
