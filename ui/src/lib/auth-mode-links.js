/**
 * Appends a prefill email to a sign-up href when the typed value looks like an email,
 * preserving any existing query (e.g. ?invite=...).
 */
export const appendEmailParam = (href, email) => {
  const trimmed = String(email || '').trim()
  if (!trimmed || !/^[^\s@]+@[^\s@]+$/.test(trimmed)) return href
  const [path, query = ''] = href.split('?')
  const params = new URLSearchParams(query)
  params.set('email', trimmed)
  return `${path}?${params.toString()}`
}
