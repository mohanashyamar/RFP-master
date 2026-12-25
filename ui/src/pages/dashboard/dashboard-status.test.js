import { describe, expect, it } from 'vitest'
import {
  API_OFFLINE_MESSAGE,
  dashboardTitle,
  resolveDashboardLoadError,
} from './dashboard-status'

describe('dashboard status copy', () => {
  it('titles the platform home Tenants', () => {
    expect(dashboardTitle(true)).toBe('Tenants')
  })

  it('keeps the API offline message free of developer commands', () => {
    expect(API_OFFLINE_MESSAGE).not.toMatch(/uvicorn/i)
    const error = new TypeError('Failed to fetch')
    expect(resolveDashboardLoadError(error)).toBe(API_OFFLINE_MESSAGE)
  })
})
