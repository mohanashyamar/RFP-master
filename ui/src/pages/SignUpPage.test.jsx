import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import SignUpPage from './SignUpPage'

const loadProfile = vi.fn()
const mockNavigate = vi.fn()

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    isAuthenticated: false,
    isLoading: false,
    user: null,
    loadProfile,
  }),
}))

vi.mock('../hooks/useSafeNavigate', () => ({
  useSafeNavigate: () => mockNavigate,
}))

vi.mock('../studio/auth-api', async () => {
  const actual = await vi.importActual('../studio/auth-api')
  return {
    ...actual,
    fetchAuthPublicConfig: vi.fn(),
    fetchSocialProviders: vi.fn(),
    previewInvitation: vi.fn(),
    signUpAccount: vi.fn(),
    verifySignUpCode: vi.fn(),
    resendSignUpCode: vi.fn(),
  }
})

import {
  fetchAuthPublicConfig,
  fetchSocialProviders,
  previewInvitation,
  signUpAccount,
  verifySignUpCode,
} from '../studio/auth-api'

describe('SignUpPage', () => {
  beforeEach(() => {
    window.sessionStorage.clear()
    loadProfile.mockReset()
    mockNavigate.mockReset()
    signUpAccount.mockReset()
    verifySignUpCode.mockReset()
    fetchSocialProviders.mockResolvedValue({
      providers: [
        { id: 'google', label: 'Google', enabled: true },
        { id: 'github', label: 'GitHub', enabled: true },
      ],
    })
    fetchAuthPublicConfig.mockResolvedValue({
      self_signup_enabled: true,
      email_delivery_configured: false,
      terms_version: '2026-12-25',
      password_policy: { min_length: 15, require_numbers: false, require_uppercase: false, require_special: false },
    })
  })

  afterEach(() => {
    cleanup()
  })

  it('creates a personal account immediately when SMTP is not configured and enters the workspace', async () => {
    const user = userEvent.setup()
    signUpAccount.mockResolvedValue({
      status: 'authenticated',
      access_token: 'tok',
      refresh_token: 'ref',
      org_id: 'alice-ws-123',
      workspace_name: 'Alice Research',
    })
    loadProfile.mockResolvedValue({ id: 'u1', org_grants: ['alice-ws-123'] })

    render(
      <MemoryRouter>
        <SignUpPage />
      </MemoryRouter>,
    )

    await user.type(screen.getByLabelText('Your name'), 'Alice Rivera')
    await user.type(screen.getByLabelText('Email'), 'alice@example.com')
    await user.type(screen.getByLabelText(/Workspace name/i), 'Alice Research')
    await user.type(screen.getByLabelText('Password'), 'strong-passphrase-2026')
    await user.type(screen.getByLabelText('Re-enter password'), 'strong-passphrase-2026')
    await user.click(screen.getByRole('checkbox'))
    await user.click(screen.getByRole('button', { name: 'Create your account' }))

    expect(signUpAccount).toHaveBeenCalledWith({
      name: 'Alice Rivera',
      email: 'alice@example.com',
      password: 'strong-passphrase-2026',
      workspaceType: 'personal',
      companyName: '',
      workspaceName: 'Alice Research',
      acceptTerms: true,
      termsVersion: '2026-12-25',
    })
    expect(loadProfile).toHaveBeenCalledTimes(1)
    expect(mockNavigate).toHaveBeenCalledWith('/app/orgs/alice-ws-123/home', { replace: true })
  })

  it('supports Company / Team workspace choice and renders social buttons + legal links', async () => {
    const user = userEvent.setup()
    signUpAccount.mockResolvedValue({
      status: 'authenticated',
      access_token: 'tok',
      refresh_token: 'ref',
      org_id: 'acme-ai-123',
      workspace_name: 'Acme AI',
    })
    loadProfile.mockResolvedValue({ id: 'u-team', org_grants: ['acme-ai-123'] })

    render(
      <MemoryRouter initialEntries={['/signup?next=%2Fapp%2Fhome']}>
        <SignUpPage />
      </MemoryRouter>,
    )

    expect(await screen.findByRole('link', { name: /Sign up with Google/i })).toHaveAttribute(
      'href',
      expect.stringContaining('/api/auth/social/google/authorize?intent=signup&next=%2Fapp%2Fhome'),
    )
    expect(screen.getByRole('link', { name: 'Terms of Service' })).toHaveAttribute('href', '/terms')
    expect(screen.getByRole('link', { name: 'Privacy Policy' })).toHaveAttribute('href', '/privacy')

    await user.click(screen.getByRole('button', { name: /Company/i }))
    await user.type(screen.getByLabelText('Your name'), 'Sam Founder')
    await user.type(screen.getByLabelText('Email'), 'sam@acme.test')
    await user.type(screen.getByLabelText('Company or team name'), 'Acme AI')
    await user.type(screen.getByLabelText('Password'), 'strong-passphrase-2026')
    await user.type(screen.getByLabelText('Re-enter password'), 'strong-passphrase-2026')
    await user.click(screen.getByRole('checkbox'))
    await user.click(screen.getByRole('button', { name: 'Create your account' }))

    expect(signUpAccount).toHaveBeenCalledWith(
      expect.objectContaining({
        workspaceType: 'team',
        companyName: 'Acme AI',
        acceptTerms: true,
      }),
    )
  })

  it('transitions to 6-digit OTP verification and persists pending email across refresh', async () => {
    const user = userEvent.setup()
    fetchAuthPublicConfig.mockResolvedValue({
      self_signup_enabled: true,
      email_delivery_configured: true,
      terms_version: '2026-12-25',
      password_policy: { min_length: 15, require_numbers: false, require_uppercase: false, require_special: false },
    })
    signUpAccount.mockResolvedValue({
      status: 'verification_required',
      email: 'cara@example.com',
      resend_cooldown_seconds: 60,
    })
    verifySignUpCode.mockResolvedValue({
      status: 'authenticated',
      access_token: 'tok',
      refresh_token: 'ref',
      org_id: 'cara-ws-999',
    })
    loadProfile.mockResolvedValue({ id: 'u2', org_grants: ['cara-ws-999'] })

    const { unmount } = render(
      <MemoryRouter>
        <SignUpPage />
      </MemoryRouter>,
    )

    await user.type(screen.getByLabelText('Your name'), 'Cara Patel')
    await user.type(screen.getByLabelText('Email'), 'cara@example.com')
    await user.type(screen.getByLabelText('Password'), 'super-strong-passphrase-99')
    await user.type(screen.getByLabelText('Re-enter password'), 'super-strong-passphrase-99')
    await user.click(screen.getByRole('checkbox'))
    await user.click(await screen.findByRole('button', { name: 'Verify email' }))

    expect(await screen.findByRole('heading', { name: 'Verify email address' })).toBeInTheDocument()

    // Simulate page refresh: remounting SignUpPage restores verify step from sessionStorage
    unmount()
    render(
      <MemoryRouter>
        <SignUpPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { name: 'Verify email address' })).toBeInTheDocument()
    expect(screen.getByText('cara@example.com')).toBeInTheDocument()

    await user.type(screen.getByLabelText('Enter 6-digit code'), '482910')
    await user.click(screen.getByRole('button', { name: 'Create your account' }))

    expect(verifySignUpCode).toHaveBeenCalledWith({ email: 'cara@example.com', code: '482910' })
    expect(mockNavigate).toHaveBeenCalledWith('/app/orgs/cara-ws-999/home', { replace: true })
  })

  it('shows disabled notice when self-signup is turned off', async () => {
    fetchAuthPublicConfig.mockResolvedValue({
      self_signup_enabled: false,
      email_delivery_configured: false,
    })
    render(
      <MemoryRouter>
        <SignUpPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { name: 'Sign-up is disabled' })).toBeInTheDocument()
  })

  it('previews an invited org from ?invite=, locks email, hides workspace choice, and passes inviteToken', async () => {
    const user = userEvent.setup()
    previewInvitation.mockResolvedValue({
      org_id: 'acme',
      org_display_name: 'Acme Corp',
      email: 'invitee@acme.test',
      role: 'member',
    })
    signUpAccount.mockResolvedValue({
      status: 'authenticated',
      org_id: 'acme',
      access_token: 'acc',
      refresh_token: 'ref',
    })
    loadProfile.mockResolvedValue({ email: 'invitee@acme.test', org_grants: ['acme'] })

    render(
      <MemoryRouter initialEntries={['/signup?invite=tok-signup-invite']}>
        <SignUpPage />
      </MemoryRouter>,
    )

    expect((await screen.findAllByText(/Acme Corp/)).length).toBeGreaterThan(0)
    const emailInput = screen.getByPlaceholderText('you@company.com')
    expect(emailInput).toHaveValue('invitee@acme.test')
    expect(emailInput).toHaveAttribute('readonly')
    expect(screen.queryByText(/Workspace name/i)).not.toBeInTheDocument()

    await user.type(screen.getByPlaceholderText('First and last name'), 'Invitee User')
    await user.type(screen.getByLabelText('Password'), 'strong-passphrase-2026')
    await user.type(screen.getByLabelText('Re-enter password'), 'strong-passphrase-2026')
    await user.click(screen.getByRole('checkbox'))
    await user.click(screen.getByRole('button', { name: /Create your account/i }))

    expect(signUpAccount).toHaveBeenCalledWith({
      name: 'Invitee User',
      email: 'invitee@acme.test',
      password: 'strong-passphrase-2026',
      workspaceType: 'personal',
      companyName: '',
      workspaceName: '',
      inviteToken: 'tok-signup-invite',
      acceptTerms: true,
      termsVersion: '2026-12-25',
    })
  })

  it('shows the top Sign in / Create account tabs with Create account active', async () => {
    render(
      <MemoryRouter>
        <SignUpPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('navigation', { name: 'Sign in or create account' })).toBeInTheDocument()
    expect(screen.getByText('Create account', { selector: '[aria-current="page"]' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    const signInLinks = screen.getAllByRole('link', { name: 'Sign in' })
    expect(signInLinks).toHaveLength(2)
    signInLinks.forEach((link) => expect(link).toHaveAttribute('href', '/login'))
  })

  it('prefills the email from /signup?email= and carries invite + email back to Sign in', async () => {
    previewInvitation.mockResolvedValue({
      org_id: 'acme',
      org_display_name: 'Acme Corp',
      email: '',
      role: 'member',
    })
    render(
      <MemoryRouter initialEntries={['/signup?invite=tok-back&email=prefill%40example.com']}>
        <SignUpPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { name: 'Create your account' })).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByPlaceholderText('you@company.com')).toHaveValue('prefill@example.com')
    })
    const signInLinks = screen.getAllByRole('link', { name: 'Sign in' })
    expect(signInLinks).toHaveLength(2)
    signInLinks.forEach((link) =>
      expect(link).toHaveAttribute('href', '/login?invite=tok-back&email=prefill%40example.com'),
    )
  })

  it('hides the top tabs when self-signup is disabled', async () => {
    fetchAuthPublicConfig.mockResolvedValue({
      self_signup_enabled: false,
      email_delivery_configured: false,
    })
    render(
      <MemoryRouter>
        <SignUpPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { name: 'Sign-up is disabled' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Sign in or create account' })).not.toBeInTheDocument()
  })

  it('requires Terms acceptance before social signup and appends accept_terms once checked', async () => {
    const user = userEvent.setup()
    fetchSocialProviders.mockResolvedValue({
      providers: [
        { id: 'google', label: 'Google', enabled: true },
        { id: 'microsoft', label: 'Microsoft', enabled: true },
      ],
    })
    render(
      <MemoryRouter initialEntries={['/signup?social_error=account_not_found&provider=google']}>
        <SignUpPage />
      </MemoryRouter>,
    )

    expect(await screen.findByRole('alert')).toHaveTextContent(
      /No account exists for this Google account yet\. Create an account first to sign in\./i,
    )

    const msLink = await screen.findByRole('link', { name: /Sign up with Microsoft/i })
    expect(msLink.getAttribute('href')).toContain('intent=signup')
    expect(msLink.getAttribute('href')).not.toContain('accept_terms=true')
    expect(msLink.querySelector('svg')).not.toBeNull()

    await user.click(msLink)
    expect(await screen.findByRole('alert')).toHaveTextContent(/accept the Terms of Service/i)

    await user.click(screen.getByRole('checkbox'))
    expect(msLink.getAttribute('href')).toContain('accept_terms=true')
    expect(msLink.getAttribute('href')).toContain('terms_version=2026-12-25')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
