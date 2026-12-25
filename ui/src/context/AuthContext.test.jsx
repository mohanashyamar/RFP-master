import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const refreshSession = vi.fn()
const fetchMe = vi.fn()
const clearAuthSession = vi.fn()

vi.mock('../studio/auth-api', () => {
  class AuthApiError extends Error {
    constructor(message, code = '', status = 0) {
      super(message)
      this.name = 'AuthApiError'
      this.code = code
      this.status = status
    }
  }
  return {
    AuthApiError,
    refreshSession: (...args) => refreshSession(...args),
    fetchMe: (...args) => fetchMe(...args),
    login: vi.fn(),
    loginOrg: vi.fn(),
    loginVendor: vi.fn(),
    logout: vi.fn(),
    startTrial: vi.fn(),
    changePassword: vi.fn(),
  }
})

vi.mock('../lib/auth-session', () => ({
  clearAuthSession: (...args) => clearAuthSession(...args),
  hasAuthSession: () => true,
}))

vi.mock('../lib/active-org-id', () => ({
  clearOrgContext: vi.fn(),
}))

vi.mock('../lib/trial-session', () => ({
  clearTrialSession: vi.fn(),
  markTrialSession: vi.fn(),
  rememberSessionEnd: vi.fn(),
  isTrialSessionMarked: () => false,
}))

import { AuthApiError } from '../studio/auth-api'
import { AuthProvider, useAuth } from './AuthContext'

const Probe = () => {
  const { user, isLoading, sessionHold } = useAuth()
  if (isLoading) return <p>loading</p>
  if (sessionHold) return <p>session-held</p>
  return <p>{user?.email || 'signed-out'}</p>
}

describe('AuthProvider bootstrap', () => {
  beforeEach(() => {
    refreshSession.mockReset()
    fetchMe.mockReset()
    clearAuthSession.mockReset()
  })

  afterEach(() => {
    cleanup()
  })

  it('keeps the session when refresh is rate limited and the profile still loads', async () => {
    refreshSession.mockRejectedValue(new AuthApiError('Rate limit exceeded.', '', 429))
    fetchMe.mockResolvedValue({ email: 'member@example.test' })
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    )
    expect(await screen.findByText('member@example.test')).toBeInTheDocument()
    expect(clearAuthSession).not.toHaveBeenCalled()
  })

  it('keeps the stored session when refresh and profile are both rate limited', async () => {
    refreshSession.mockRejectedValue(new AuthApiError('Rate limit exceeded.', '', 429))
    fetchMe.mockRejectedValue(new AuthApiError('Rate limit exceeded.', '', 429))
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    )
    expect(await screen.findByText('session-held', {}, { timeout: 3000 })).toBeInTheDocument()
    expect(clearAuthSession).not.toHaveBeenCalled()
  })

  it('clears the session when refresh rejects the credentials', async () => {
    refreshSession.mockRejectedValue(new AuthApiError('Invalid or expired token.', '', 401))
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    )
    await waitFor(() => {
      expect(screen.getByText('signed-out')).toBeInTheDocument()
    })
    expect(clearAuthSession).toHaveBeenCalled()
    expect(fetchMe).not.toHaveBeenCalled()
  })
})
