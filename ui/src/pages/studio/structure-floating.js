/** Matches backend `STRUCTURE_FLOATING_TAG` / `is_structure_floating`. */

export const STRUCTURE_FLOATING_TAG = '_structure_floating'

export const isStructureFloating = (node) => {
  const value = node?.default_tags?.[STRUCTURE_FLOATING_TAG]
  if (value === true) return true
  if (value == null || value === '') return false
  return String(value).trim().toLowerCase() === 'true'
}

/** User-visible default_tags only (hides internal structure markers). */
export const visibleDefaultTags = (node) => {
  const tags = node?.default_tags
  if (!tags || typeof tags !== 'object') return {}
  return Object.fromEntries(
    Object.entries(tags).filter(([key]) => key !== STRUCTURE_FLOATING_TAG),
  )
}
