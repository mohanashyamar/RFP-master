import { render, screen, waitFor, act } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import {
  AUTH_SESSION_CLEARED_EVENT,
  fetchWithAuthRetry,
  isPublicAuthPath,
  notifyAuthSessionCleared,
} from './api-client'
import { AuthProvider, useAuth } from '../context/AuthContext'
import * as authSession from './auth-session'
import * as authApi from '../studio/auth-api'

describe('Cross-layer auth session sync & 401 refresh retry', () => {
  const originalFetch = global.fetch

  beforeEach(() => {
    vi.restoreAllMocks()
  })

  afterEach(() => {
    global.fetch = originalFetch
  })

  it('skips 401 refresh-retry only for public auth paths and allows authenticated /api/auth/* routes', () => {
    expect(isPublicAuthPath('/api/auth/login')).toBe(true)
    expect(isPublicAuthPath('/api/auth/refresh')).toBe(true)
    expect(isPublicAuthPath('/api/auth/logout')).toBe(true)
    expect(isPublicAuthPath('/api/auth/signup')).toBe(true)
    expect(isPublicAuthPath('/api/auth/social/google/authorize')).toBe(true)
    expect(isPublicAuthPath('/api/auth/social/callback')).toBe(true)
    expect(isPublicAuthPath('/api/auth/passkey/authenticate')).toBe(true)

    // Authenticated /api/auth/* endpoints MUST be eligible for 401 refresh-retry
    expect(isPublicAuthPath('/api/auth/me')).toBe(false)
    expect(isPublicAuthPath('/api/auth/sessions')).toBe(false)
    expect(isPublicAuthPath('/api/auth/mfa/status')).toBe(false)
    expect(isPublicAuthPath('/api/auth/social/links')).toBe(false)
    expect(isPublicAuthPath('/api/auth/change-password')).toBe(false)
    expect(isPublicAuthPath('/api/auth/passkeys')).toBe(false)
  })

  it('dispatches AUTH_SESSION_CLEARED_EVENT when mid-session 401 refresh fails with 401', async () => {
    vi.spyOn(authSession, 'hasAuthSession').mockReturnValue(true)
    vi.spyOn(authSession, 'isAccessTokenExpired').mockReturnValue(false)
    const clearSpy = vi.spyOn(authSession, 'clearAuthSession').mockImplementation(() => {})
    vi.spyOn(authApi, 'refreshSession').mockRejectedValue(new authApi.AuthApiError('Expired', 'expired', 401))

    global.fetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Token expired' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const clearedHandler = vi.fn()
    window.addEventListener(AUTH_SESSION_CLEARED_EVENT, clearedHandler)
    try {
      await expect(fetchWithAuthRetry({ url: '/api/auth/social/links' })).rejects.toThrow()
      expect(clearSpy).toHaveBeenCalledTimes(1)
      expect(clearedHandler).toHaveBeenCalledTimes(1)
    } finally {
      window.removeEventListener(AUTH_SESSION_CLEARED_EVENT, clearedHandler)
    }
  })

  it('AuthProvider clears user immediately on AUTH_SESSION_CLEARED_EVENT and logs non-network logout errors', async () => {
    vi.spyOn(authSession, 'hasAuthSession').mockReturnValue(true)
    vi.spyOn(authApi, 'refreshSession').mockResolvedValue({})
    vi.spyOn(authApi, 'fetchMe').mockResolvedValue({
      user_id: 'u-1',
      email: 'alice@example.test',
      is_platform_admin: false,
      org_grants: ['acme'],
      org_memberships: [{ org_id: 'acme', role: 'member' }],
    })
    vi.spyOn(authApi, 'logout').mockRejectedValue(new authApi.AuthApiError('Server error', 'server_error', 500))
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})

    let latestAuth = null
    const Probe = () => {
      latestAuth = useAuth()
      return <div data-testid="auth-state">{latestAuth.isAuthenticated ? 'signed-in' : 'signed-out'}</div>
    }

    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    )

    await waitFor(() => expect(screen.getByTestId('auth-state').textContent).toBe('signed-in'))

    // Mid-session event immediately signs user out
    act(() => {
      notifyAuthSessionCleared()
    })
    await waitFor(() => expect(screen.getByTestId('auth-state').textContent).toBe('signed-out'))

    // Logout logs non-network error while still completing cleanly
    await act(async () => {
      await latestAuth.logout()
    })
    expect(warnSpy).toHaveBeenCalledWith('Logout request failed:', expect.any(Error))
  })
})
