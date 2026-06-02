/** Flexible hierarchy defaults when API rules are present but add_options is empty. */
export const DEFAULT_ADD_OPTIONS = [
  { type: 'division', label: 'Division', parent_types: ['organization'] },
  { type: 'team', label: 'Team', parent_types: ['organization', 'division'] },
  {
    type: 'collection',
    label: 'Collection',
    parent_types: ['organization', 'division', 'team'],
  },
]

export const addOptionsFromRules = (rules) => {
  const opts = rules?.add_options
  if (Array.isArray(opts) && opts.length > 0) {
    return opts.map((o) => ({
      type: o.type,
      label: o.label,
      parentTypes: o.parent_types || o.parentTypes || [],
    }))
  }
  return DEFAULT_ADD_OPTIONS.map((o) => ({
    type: o.type,
    label: o.label,
    parentTypes: o.parent_types || o.parentTypes,
  }))
}

const TYPE_LABELS = {
  organization: 'organization',
  division: 'division',
  team: 'team',
  collection: 'collection',
  library: 'library',
}

export const describeInvalidPlacement = (childType, parentType) => {
  const child = TYPE_LABELS[childType] || childType
  const parent = TYPE_LABELS[parentType] || parentType
  return `A ${child} cannot be placed under a ${parent}.`
}

export const canDropOnParent = (rules, childType, parentType) => {
  if (!rules) return false
  const allowed = rules.allowed_parent_types?.[childType]
  if (Array.isArray(allowed)) {
    return allowed.includes(parentType)
  }
  const fallback = DEFAULT_ADD_OPTIONS.find((o) => o.type === childType)
  return Boolean(fallback?.parent_types?.includes(parentType))
}
