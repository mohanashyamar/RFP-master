import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import LoginPage from './LoginPage'

const login = vi.fn()
const startTrial = vi.fn()

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    login,
    startTrial,
    isAuthenticated: false,
    isLoading: false,
    user: null,
  }),
}))

vi.mock('../studio/auth-api', async () => {
  const actual = await vi.importActual('../studio/auth-api')
  return {
    ...actual,
    fetchAuthPublicConfig: vi.fn(),
    fetchTrialStatus: vi.fn(),
    fetchSocialProviders: vi.fn(),
    lookupAuthIdentifier: vi.fn(),
  }
})

vi.mock('../lib/org-admin-api', () => ({
  getSsoStatus: vi.fn().mockResolvedValue({ enabled: false }),
}))

import {
  fetchAuthPublicConfig,
  fetchSocialProviders,
  fetchTrialStatus,
  lookupAuthIdentifier,
} from '../studio/auth-api'
import { getSsoStatus } from '../lib/org-admin-api'

describe('LoginPage (Amazon-style two-step sign-in)', () => {
  beforeEach(() => {
    login.mockReset()
    startTrial.mockReset()
    fetchAuthPublicConfig.mockResolvedValue({
      self_signup_enabled: true,
      email_delivery_configured: false,
      password_reset_enabled: false,
    })
    fetchTrialStatus.mockResolvedValue({ enabled: false })
    fetchSocialProviders.mockResolvedValue({ providers: [] })
    lookupAuthIdentifier.mockResolvedValue({ next_step: 'password', sso: null })
    getSsoStatus.mockResolvedValue({ enabled: false })
  })

  afterEach(() => {
    cleanup()
  })

  it('renders step 1 email prompt with Continue and Create your account', async () => {
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { name: 'Nexus RAG Platform' })).toBeInTheDocument()
    expect(screen.getByLabelText('Email address')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Continue' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
    expect(screen.getByText('New to Nexus RAG Platform?')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Create your account' })).toHaveAttribute('href', '/signup')
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Try the demo' })).not.toBeInTheDocument()
    })
  })

  it('advances to step 2 password with Change link, Show/Hide toggle, and Forgot password link', async () => {
    const user = userEvent.setup()
    login.mockResolvedValue({ id: 'u1', org_grants: ['ws-1'], is_platform_admin: false })
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )

    await user.type(screen.getByLabelText('Email address'), 'alice@example.com')
    await user.click(screen.getByRole('button', { name: 'Continue' }))

    expect(await screen.findByLabelText('Password')).toBeInTheDocument()
    expect(screen.getByText('alice@example.com')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Forgot password?' })).toHaveAttribute(
      'href',
      '/forgot-password?email=alice%40example.com',
    )

    const pwInput = screen.getByLabelText('Password')
    expect(pwInput).toHaveAttribute('type', 'password')
    await user.click(screen.getByRole('button', { name: 'Show password' }))
    expect(pwInput).toHaveAttribute('type', 'text')

    // Clicking Change returns to Step 1 with email preserved
    await user.click(screen.getByRole('button', { name: 'Change' }))
    expect(screen.getByLabelText('Email address')).toHaveValue('alice@example.com')
  })

  it('offers enterprise SSO when domain lookup returns sso', async () => {
    const user = userEvent.setup()
    lookupAuthIdentifier.mockResolvedValue({
      next_step: 'sso',
      sso: {
        org_id: 'acme-corp',
        provider: 'oidc',
        force_sso: true,
        authorize_url: '/api/auth/sso/acme-corp/authorize',
      },
    })
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )
    await user.type(screen.getByLabelText('Email address'), 'dev@acme.com')
    await user.click(screen.getByRole('button', { name: 'Continue' }))

    expect(await screen.findByRole('link', { name: 'Continue with SSO' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Use password instead' })).not.toBeInTheDocument()
  })

  it('shows the trial entry when trial login is enabled', async () => {
    fetchTrialStatus.mockResolvedValue({ enabled: true })
    const user = userEvent.setup()
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )
    const trial = await screen.findByRole('button', { name: 'Try the demo' })
    await user.click(trial)
    expect(startTrial).toHaveBeenCalledTimes(1)
  })

  it('explains when the demo check fails', async () => {
    fetchTrialStatus.mockRejectedValue(new Error('Rate limit exceeded.'))
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )
    expect(await screen.findByText('The demo could not be checked. Refresh the page to try again.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Try the demo' })).not.toBeInTheDocument()
  })

  it('shows one SSO action after an SSO error', async () => {
    getSsoStatus.mockResolvedValue({ enabled: true })
    render(
      <MemoryRouter initialEntries={['/login?org=org-a&sso_error=1']}>
        <LoginPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('link', { name: 'Try SSO again' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Sign in with SSO' })).not.toBeInTheDocument()
  })

  it('preserves ?invite= in sessionStorage and appends it to social authorize links', async () => {
    window.sessionStorage.clear()
    fetchSocialProviders.mockResolvedValue({
      providers: [{ id: 'google', label: 'Google', enabled: true }],
    })

    render(
      <MemoryRouter initialEntries={['/login?invite=tok-login-preserve']}>
        <LoginPage />
      </MemoryRouter>,
    )

    const googleLink = await screen.findByRole('link', { name: /Google/i })
    expect(googleLink.getAttribute('href')).toContain('/api/auth/social/google/authorize?intent=login&invite=tok-login-preserve')
    expect(window.sessionStorage.getItem('rag_studio_pending_invite_token')).toBe('tok-login-preserve')
  })

  it('renders distinct recovery messages for cancelled social and sso_not_member errors', async () => {
    render(
      <MemoryRouter initialEntries={['/login?social_error=cancelled']}>
        <LoginPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('alert')).toHaveTextContent(/cancelled at the provider/i)
    cleanup()

    render(
      <MemoryRouter initialEntries={['/login?sso_error=sso_not_member&org=acme']}>
        <LoginPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('alert')).toHaveTextContent(/not a member of this organization/i)
  })

  it('shows the top Sign in / Create account tabs when self-signup is enabled', async () => {
    window.sessionStorage.clear()
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )
    const tabs = await screen.findByRole('navigation', { name: 'Sign in or create account' })
    expect(tabs).toBeInTheDocument()
    const active = screen.getByText('Sign in', { selector: '[aria-current="page"]' })
    expect(active).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Create account' })).toHaveAttribute('href', '/signup')
  })

  it('carries a pending invite token into the top Create account tab', async () => {
    window.sessionStorage.clear()
    render(
      <MemoryRouter initialEntries={['/login?invite=tok-tabs']}>
        <LoginPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('link', { name: 'Create account' })).toHaveAttribute(
      'href',
      '/signup?invite=tok-tabs',
    )
  })

  it('hides the top Sign in / Create account tabs when self-signup is disabled', async () => {
    window.sessionStorage.clear()
    fetchAuthPublicConfig.mockResolvedValue({ self_signup_enabled: false })
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )
    await waitFor(() => {
      expect(screen.queryByRole('navigation', { name: 'Sign in or create account' })).not.toBeInTheDocument()
    })
    expect(screen.queryByRole('link', { name: 'Create your account' })).not.toBeInTheDocument()
  })

  it('keeps the sign-up link on the password step and carries the entered email to /signup', async () => {
    window.sessionStorage.clear()
    const user = userEvent.setup()
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )
    await user.type(screen.getByLabelText('Email address'), 'new.user@example.com')
    await user.click(screen.getByRole('button', { name: 'Continue' }))

    expect(await screen.findByLabelText('Password')).toBeInTheDocument()
    expect(screen.getByText('New to Nexus RAG Platform?')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Create your account' })).toHaveAttribute(
      'href',
      '/signup?email=new.user%40example.com',
    )
    expect(screen.getByRole('link', { name: 'Create account' })).toHaveAttribute(
      'href',
      '/signup?email=new.user%40example.com',
    )
  })

  it('renders Microsoft social button with intent=login and displays account_not_found copy', async () => {
    fetchSocialProviders.mockResolvedValue({
      providers: [
        { id: 'google', label: 'Google', enabled: true },
        { id: 'microsoft', label: 'Microsoft', enabled: true },
      ],
    })
    render(
      <MemoryRouter initialEntries={['/login?social_error=account_not_found&provider=microsoft']}>
        <LoginPage />
      </MemoryRouter>,
    )
    const msLink = await screen.findByRole('link', { name: /Continue with Microsoft/i })
    expect(msLink.getAttribute('href')).toContain('/api/auth/social/microsoft/authorize?intent=login')
    expect(msLink.querySelector('svg')).not.toBeNull()
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /No account exists for this Microsoft account yet. Create an account first to sign in./i,
    )
  })
})
