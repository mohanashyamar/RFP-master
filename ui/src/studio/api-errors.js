/** Parse FastAPI error `detail` (string, array, or RFC7807 object) for display. */

const formatValidationErrors = (items) =>
  items
    .map((item) => {
      if (item == null) return ''
      if (typeof item === 'string') return item
      if (typeof item.msg === 'string') return item.msg
      if (typeof item.message === 'string') return item.message
      return JSON.stringify(item)
    })
    .filter(Boolean)
    .join('; ')

export const parseApiDetail = (detail) => {
  if (detail == null) return 'Request failed'
  if (Array.isArray(detail)) {
    const message = formatValidationErrors(detail)
    return message || 'Request failed'
  }
  if (typeof detail === 'string') {
    try {
      const parsed = JSON.parse(detail)
      if (parsed && typeof parsed === 'object') {
        if (Array.isArray(parsed)) return formatValidationErrors(parsed)
        if (typeof parsed.detail === 'string') return parsed.detail
        return parsed.message || parsed.status || JSON.stringify(parsed)
      }
    } catch {
      return detail
    }
    return detail
  }
  if (typeof detail === 'object') {
    if (typeof detail.detail === 'string') return detail.detail
    if (typeof detail.message === 'string') return detail.message
    if (typeof detail.status === 'string') return detail.status
    return JSON.stringify(detail)
  }
  return String(detail)
}
