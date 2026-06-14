import { ApiHttpError } from '../../lib/api-http-error'

export const isDesignVersionConflict = (error) => {
  if (!(error instanceof ApiHttpError)) return false
  if (error.status !== 409) return false
  const detail = error.body?.detail
  if (typeof detail === 'object' && detail?.code === 'CONFLICT') return true
  return false
}

export const parseDesignConflict = (error) => {
  if (!isDesignVersionConflict(error)) return null
  const detail = error.body?.detail
  if (typeof detail !== 'object') return null
  return {
    storedVersion: detail.stored_version,
    expectedVersion: detail.expected_version,
    design: detail.design,
  }
}
