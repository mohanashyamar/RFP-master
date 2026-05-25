export const TEMPLATE_ID_RE = /^[a-z0-9][a-z0-9_-]{0,63}$/

export const slugFromLabel = (label) => {
  const slug = label
    .trim()
    .toLowerCase()
    .replaceAll(/\s+/g, '_')
    .replaceAll(/[^a-z0-9_-]/g, '')
    .slice(0, 64)
  return slug || 'template'
}

export const validateUserTemplate = (userTemplate) => {
  if (!userTemplate?.includes('{{question}}')) {
    return 'User template must include {{question}}.'
  }
  return ''
}

export const validateTemplateId = (id) => {
  if (!id?.trim()) return 'Template id is required.'
  if (!TEMPLATE_ID_RE.test(id.trim())) {
    return 'Use 1–64 characters: lowercase letters, numbers, hyphens, underscores.'
  }
  return ''
}
