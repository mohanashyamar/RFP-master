/** Parse FastAPI error `detail` (string or JSON-string) for display. */

export const parseApiDetail = (detail) => {
  if (detail == null) return 'Request failed'
  if (typeof detail === 'string') {
    try {
      const parsed = JSON.parse(detail)
      if (parsed && typeof parsed === 'object') {
        return parsed.message || parsed.status || JSON.stringify(parsed)
      }
    } catch {
      return detail
    }
    return detail
  }
  if (typeof detail === 'object') {
    return detail.message || detail.status || JSON.stringify(detail)
  }
  return String(detail)
}
