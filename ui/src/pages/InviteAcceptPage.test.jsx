import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearPendingInviteToken, getPendingInviteToken } from '../lib/pending-invite'
import InviteAcceptPage from './InviteAcceptPage'

const mockNavigate = vi.fn()
const mockLogout = vi.fn()
const mockLoadProfile = vi.fn()
let mockAuthState = {
  user: null,
  isAuthenticated: false,
  logout: mockLogout,
  loadProfile: mockLoadProfile,
}

vi.mock('../context/AuthContext', () => ({
  useAuth: () => mockAuthState,
}))

vi.mock('../hooks/useSafeNavigate', () => ({
  useSafeNavigate: () => mockNavigate,
}))

vi.mock('../studio/auth-api', async () => {
  const actual = await vi.importActual('../studio/auth-api')
  return {
    ...actual,
    previewInvitation: vi.fn(),
    acceptInvitation: vi.fn(),
  }
})

import { acceptInvitation, previewInvitation } from '../studio/auth-api'

describe('InviteAcceptPage', () => {
  beforeEach(() => {
    window.sessionStorage.clear()
    clearPendingInviteToken()
    mockNavigate.mockReset()
    mockLogout.mockReset().mockResolvedValue(undefined)
    mockLoadProfile.mockReset().mockResolvedValue({
      email: 'invitee@acme.test',
      org_grants: ['acme'],
      must_change_password: false,
      mfa_enrollment_required: false,
    })
    previewInvitation.mockReset()
    acceptInvitation.mockReset()
    mockAuthState = {
      user: null,
      isAuthenticated: false,
      logout: mockLogout,
      loadProfile: mockLoadProfile,
    }
    window.history.replaceState(null, '', '/invite/accept#token=tok-invite-12345678')
  })

  afterEach(() => {
    cleanup()
  })

  it('auto signs in a new user and redirects directly into the invited org', async () => {
    const user = userEvent.setup()
    previewInvitation.mockResolvedValue({
      org_id: 'acme',
      org_display_name: 'Acme Corp',
      email: 'invitee@acme.test',
      role: 'member',
      force_sso: false,
      existing_user: false,
      password_required: true,
    })
    acceptInvitation.mockResolvedValue({
      status: 'authenticated',
      next: 'app',
      org_id: 'acme',
      org_display_name: 'Acme Corp',
      role: 'member',
      access_token: 'acc-tok',
      refresh_token: 'ref-tok',
    })

    render(
      <MemoryRouter>
        <InviteAcceptPage />
      </MemoryRouter>,
    )

    expect(await screen.findByText(/Acme Corp/)).toBeInTheDocument()
    await user.type(screen.getByLabelText('Display name'), 'Invitee')
    await user.type(screen.getByLabelText('New password'), 'strong-passphrase-2026')
    await user.click(screen.getByRole('button', { name: 'Accept invitation' }))

    await waitFor(() => {
      expect(acceptInvitation).toHaveBeenCalledWith({
        token: 'tok-invite-12345678',
        password: 'strong-passphrase-2026',
        display_name: 'Invitee',
      })
      expect(mockLoadProfile).toHaveBeenCalled()
      expect(mockNavigate).toHaveBeenCalledWith('/app/orgs/acme/home', { replace: true })
    })
    expect(getPendingInviteToken()).toBe('')
  })

  it('shows email mismatch UI and signs out to switch accounts while preserving the invite token', async () => {
    const user = userEvent.setup()
    mockAuthState = {
      user: { email: 'other@company.test' },
      isAuthenticated: true,
      logout: mockLogout,
      loadProfile: mockLoadProfile,
    }
    previewInvitation.mockResolvedValue({
      org_id: 'acme',
      org_display_name: 'Acme Corp',
      email: 'invitee@acme.test',
      role: 'member',
      force_sso: false,
      existing_user: true,
      password_required: false,
    })

    render(
      <MemoryRouter>
        <InviteAcceptPage />
      </MemoryRouter>,
    )

    expect(await screen.findByText(/other@company.test/)).toBeInTheDocument()
    expect(screen.getByText(/invitee@acme.test/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Sign out & switch account/i }))
    await waitFor(() => {
      expect(mockLogout).toHaveBeenCalled()
      expect(getPendingInviteToken()).toBe('tok-invite-12345678')
      expect(mockNavigate).toHaveBeenCalledWith(
        '/login?invite=tok-invite-12345678&org=acme&email=invitee%40acme.test',
        { replace: true },
      )
    })
  })

  it('routes an unauthenticated existing user through /login with the invite token instead of password bypass', async () => {
    previewInvitation.mockResolvedValue({
      org_id: 'acme',
      org_display_name: 'Acme Corp',
      email: 'invitee@acme.test',
      role: 'member',
      force_sso: false,
      existing_user: true,
      password_required: false,
    })

    render(
      <MemoryRouter>
        <InviteAcceptPage />
      </MemoryRouter>,
    )

    const link = await screen.findByRole('link', { name: /Sign in first/i })
    expect(link).toHaveAttribute(
      'href',
      '/login?invite=tok-invite-12345678&org=acme&email=invitee%40acme.test',
    )
    expect(screen.queryByLabelText('Current password')).not.toBeInTheDocument()
  })
})
