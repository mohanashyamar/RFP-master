/** Fallback when /api/workspace/structure has no rules block yet. */
export const DEFAULT_ADD_OPTIONS = [
  { type: 'division', label: 'Division', parent_types: ['organization'] },
  { type: 'team', label: 'Team', parent_types: ['organization', 'division'] },
  {
    type: 'collection',
    label: 'Collection',
    parent_types: ['organization', 'division', 'team', 'collection'],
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

export const canDropOnParent = (rules, childType, parentType) => {
  const allowed = rules?.allowed_parent_types?.[childType]
  if (Array.isArray(allowed)) {
    return allowed.includes(parentType)
  }
  const fallback = DEFAULT_ADD_OPTIONS.find((o) => o.type === childType)
  return Boolean(fallback?.parent_types?.includes(parentType))
}
