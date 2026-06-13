import { useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { sanitizeInternalPath } from '../lib/safe-internal-path'

/**
 * @param {string} [fallback='/app/home']
 */
export const useSafeNavigate = (fallback = '/app/home') => {
  const navigate = useNavigate()
  return useCallback(
    (to, options) => navigate(sanitizeInternalPath(to, fallback), options),
    [navigate, fallback],
  )
}
