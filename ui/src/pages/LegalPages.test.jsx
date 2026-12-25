import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import PrivacyPage from './PrivacyPage'
import SsoCallbackPage from './SsoCallbackPage'
import TermsPage from './TermsPage'

const loadProfile = vi.fn()
const mockNavigate = vi.fn()

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ loadProfile }),
}))

vi.mock('../hooks/useSafeNavigate', () => ({
  useSafeNavigate: () => mockNavigate,
}))

vi.mock('../studio/auth-api', async () => {
  const actual = await vi.importActual('../studio/auth-api')
  return {
    ...actual,
    exchangeSsoToken: vi.fn(),
  }
})

import { exchangeSsoToken } from '../studio/auth-api'

describe('Legal pages and SSO org landing', () => {
  afterEach(() => {
    cleanup()
    window.history.replaceState(null, '', '/')
  })

  it('renders public Terms of Service and Privacy Policy pages', () => {
    render(
      <MemoryRouter>
        <TermsPage />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { name: 'Terms of Service' })).toBeInTheDocument()
    cleanup()

    render(
      <MemoryRouter>
        <PrivacyPage />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { name: 'Privacy Policy' })).toBeInTheDocument()
  })

  it('activates the SSO org from #org= even when user belongs to multiple orgs', async () => {
    window.history.replaceState(null, '', '/login/sso/callback#exchange=sso-tok-1&org=beta')
    exchangeSsoToken.mockResolvedValue({ access_token: 'a', refresh_token: 'r' })
    loadProfile.mockResolvedValue({ id: 'u1', org_grants: ['alpha', 'beta'] })

    render(
      <MemoryRouter>
        <SsoCallbackPage />
      </MemoryRouter>,
    )

    await vi.waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith('/app/orgs/beta/home', { replace: true })
    })
  })
})
