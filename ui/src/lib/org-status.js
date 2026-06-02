/** Derive org query gate and warm labels from API org records. */

export const deriveQueryGate = (org) => {
  if (org?.runtime_error) return 'error'
  if (org?.query_allowed === false) return 'blocked'
  return 'queryable'
}

export const deriveWarmState = (org) => {
  if (deriveQueryGate(org) !== 'queryable') return 'none'
  if (org?.warm_mode === 'full') return 'warm'
  if (org?.warm_mode === 'partial') return 'partial'
  return 'cold'
}

export const isOrgWarm = (org) => {
  const warm = deriveWarmState(org)
  return warm === 'warm' || warm === 'partial'
}

export const orgContextStatusLabel = (org, runningProjectCount, totalLibraries) => {
  if (deriveQueryGate(org) === 'blocked') return 'blocked'
  if (deriveQueryGate(org) === 'error') return 'error'
  const warm = deriveWarmState(org)
  if (warm === 'warm') return 'warm (all libraries)'
  if (warm === 'partial') {
    const warmed = org?.warmed_count ?? runningProjectCount ?? 0
    const total = org?.total_collections ?? totalLibraries ?? warmed
    return `warm (${warmed}/${total || warmed} libraries)`
  }
  return 'cold — first query may be slower'
}
