import PropTypes from 'prop-types'
import { deriveQueryGate, deriveWarmState } from '../lib/org-status'

const BADGE_BASE = 'inline-flex items-center gap-1 text-xs font-medium px-2 py-0.5 rounded-full'

const QUERY_STYLES = {
  queryable: 'bg-green-50 text-green-700',
  blocked: 'bg-red-50 text-red-700',
  error: 'bg-amber-50 text-amber-800',
}

const QUERY_LABELS = {
  queryable: 'Queryable',
  blocked: 'Blocked',
  error: 'Error',
}

const WARM_STYLES = {
  warm: 'bg-green-50 text-green-700',
  partial: 'bg-amber-50 text-amber-800',
  cold: 'bg-slate-100 text-slate-600',
}

const WARM_LABELS = {
  warm: 'Warm',
  partial: 'Partial',
  cold: 'Cold',
}

export const QueryGateBadge = ({ org }) => {
  const gate = deriveQueryGate(org)
  return (
    <span
      className={`${BADGE_BASE} ${QUERY_STYLES[gate]}`}
      aria-label={`Query status: ${QUERY_LABELS[gate]}`}
      title={org?.runtime_error || undefined}
    >
      {QUERY_LABELS[gate]}
    </span>
  )
}

QueryGateBadge.propTypes = {
  org: PropTypes.object.isRequired,
}

export const WarmStateBadge = ({ org }) => {
  const warm = deriveWarmState(org)
  if (warm === 'none') return null
  return (
    <span
      className={`${BADGE_BASE} ${WARM_STYLES[warm]}`}
      aria-label={`Warm status: ${WARM_LABELS[warm]}`}
    >
      {WARM_LABELS[warm]}
    </span>
  )
}

WarmStateBadge.propTypes = {
  org: PropTypes.object.isRequired,
}

export const OrgStatusBadges = ({ org }) => (
  <>
    <QueryGateBadge org={org} />
    <WarmStateBadge org={org} />
  </>
)

OrgStatusBadges.propTypes = {
  org: PropTypes.object.isRequired,
}
