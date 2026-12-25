import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { buildQrSvgPath } from '../lib/qr-svg'
import { clearAuthSession, getRefreshToken, setAuthTokens } from '../lib/auth-session'
import { OtpInput } from '../components/auth/OtpInput'
import { MfaChallengeField } from '../components/auth/MfaChallengeField'
import { EmailVerificationBanner } from '../components/auth/EmailVerificationBanner'
import MfaEnrollmentPage from './MfaEnrollmentPage'
import AccountSecurityPage from './AccountSecurityPage'
import ForgotPasswordPage from './ForgotPasswordPage'

const mockUseAuth = vi.fn()
vi.mock('../context/AuthContext', () => ({
  useAuth: () => mockUseAuth(),
  useOptionalAuth: () => mockUseAuth(),
}))

const mockSetupMfa = vi.fn()
const mockFetchMfaStatus = vi.fn()
const mockFetchLinkedSocialProviders = vi.fn()
const mockFetchActiveSessions = vi.fn()
const mockFetchPublicAuthConfig = vi.fn()

vi.mock('../studio/auth-api', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    setupMfa: (...args) => mockSetupMfa(...args),
    fetchMfaStatus: (...args) => mockFetchMfaStatus(...args),
    fetchLinkedSocialProviders: (...args) => mockFetchLinkedSocialProviders(...args),
    fetchActiveSessions: (...args) => mockFetchActiveSessions(...args),
    fetchPublicAuthConfig: (...args) => mockFetchPublicAuthConfig(...args),
  }
})

describe('Wave 5 & Wave 6 Auth UI', () => {
  afterEach(() => {
    cleanup()
  })

  beforeEach(() => {
    vi.clearAllMocks()
    clearAuthSession()
    mockFetchMfaStatus.mockResolvedValue({
      enrolled: true,
      verified: true,
      enrollment_required: false,
      recovery_codes_remaining: 2,
    })
    mockFetchLinkedSocialProviders.mockResolvedValue({
      links: [{ provider: 'google', subject: 'sub-1', email: 'alice@example.com' }],
    })
    mockFetchActiveSessions.mockResolvedValue({
      sessions: [
        {
          id: 'sess-1',
          created_at: '2026-12-25T00:00:00Z',
          expires_at: '2027-01-01T00:00:00Z',
          last_used_at: '2026-12-25T06:00:00Z',
          user_agent: 'Mozilla/5.0 Chrome',
          ip_address: '10.0.0.1',
          is_current: true,
        },
      ],
    })
    mockFetchPublicAuthConfig.mockResolvedValue({
      password_reset_enabled: true,
      password_policy: { min_length: 8 },
    })
  })

  it('generates a crisp local SVG QR code path for otpauth:// URI', () => {
    const uri = 'otpauth://totp/RAG%20Studio:alice%40example.com?secret=JBSWY3DPEHPK3PXP&issuer=RAG%20Studio'
    const qr = buildQrSvgPath(uri)
    expect(qr.viewBox).toMatch(/^0 0 \d+ \d+$/)
    expect(qr.path.length).toBeGreaterThan(200)
    expect(qr.size).toBeGreaterThanOrEqual(21)
  })

  it('OtpInput strips spaces and dashes on paste and uses one-time-code autocomplete', () => {
    const onChange = vi.fn()
    render(<OtpInput value="" onChange={onChange} />)
    const input = screen.getByLabelText(/6-digit verification code/i)
    expect(input).toHaveAttribute('autocomplete', 'one-time-code')
    fireEvent.paste(input, {
      clipboardData: { getData: () => ' 123-456 ' },
    })
    expect(onChange).toHaveBeenCalledWith('123456')
  })

  it('MfaChallengeField toggles between numeric OTP and alphanumeric recovery code input', () => {
    const onChange = vi.fn()
    const onToggle = vi.fn()
    const { rerender } = render(
      <MfaChallengeField
        value=""
        onChange={onChange}
        useRecoveryCode={false}
        onToggleRecoveryCode={onToggle}
      />,
    )
    expect(screen.getByRole('textbox')).toHaveAttribute('inputmode', 'numeric')
    fireEvent.click(screen.getByRole('button', { name: /use a recovery code/i }))
    expect(onToggle).toHaveBeenCalledWith(true)

    rerender(
      <MfaChallengeField
        value=""
        onChange={onChange}
        useRecoveryCode={true}
        onToggleRecoveryCode={onToggle}
      />,
    )
    expect(screen.getByRole('textbox')).toHaveAttribute('inputmode', 'text')
  })

  it('MfaEnrollmentPage renders local SVG QR code when setup key is generated', async () => {
    mockUseAuth.mockReturnValue({
      user: {
        user_id: 'u-1',
        email: 'alice@example.com',
        mfa_enrollment_required: true,
        mfa_enrolled: false,
      },
      isLoading: false,
      loadProfile: vi.fn(),
      logout: vi.fn(),
    })
    mockSetupMfa.mockResolvedValue({
      secret: 'JBSWY3DPEHPK3PXP',
      provisioning_uri: 'otpauth://totp/RAG%20Studio:alice@example.com?secret=JBSWY3DPEHPK3PXP',
    })

    render(
      <MemoryRouter initialEntries={['/enroll-mfa']}>
        <MfaEnrollmentPage />
      </MemoryRouter>,
    )
    fireEvent.click(screen.getByRole('button', { name: /generate setup qr code/i }))
    await waitFor(() => {
      expect(screen.getByRole('img', { name: /authenticator app qr code/i })).toBeInTheDocument()
    })
    expect(screen.getByText('JBSWY3DPEHPK3PXP')).toBeInTheDocument()
  })

  it('AccountSecurityPage renders passwordless set-password, MFA card, linked providers, and sessions', async () => {
    mockUseAuth.mockReturnValue({
      user: {
        user_id: 'u-1',
        email: 'alice@example.com',
        email_verified: true,
        password_login_enabled: false,
        org_grants: ['org-1'],
      },
      loadProfile: vi.fn(),
      expireSession: vi.fn(),
    })

    render(
      <MemoryRouter initialEntries={['/account/security']}>
        <AccountSecurityPage />
      </MemoryRouter>,
    )
    expect(screen.getByText(/set a local password/i)).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByText(/2 recovery codes left/i)).toBeInTheDocument()
      expect(screen.getByText(/google/i)).toBeInTheDocument()
      expect(screen.getByText(/this device/i)).toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: /sign out all devices/i })).toBeInTheDocument()
  })

  it('EmailVerificationBanner appears only when email_verified is false', () => {
    mockUseAuth.mockReturnValue({
      user: { email: 'unverified@example.com', email_verified: false, is_trial: false },
      loadProfile: vi.fn(),
    })
    const { rerender } = render(<EmailVerificationBanner />)
    expect(screen.getByText(/verify your email address/i)).toBeInTheDocument()

    mockUseAuth.mockReturnValue({
      user: { email: 'verified@example.com', email_verified: true, is_trial: false },
      loadProfile: vi.fn(),
    })
    rerender(<EmailVerificationBanner />)
    expect(screen.queryByText(/verify your email address/i)).not.toBeInTheDocument()
  })

  it('auth-session never stores refresh token in web storage and scrubs legacy keys', () => {
    window.localStorage.setItem('rag-studio:refresh-token', 'legacy-secret')
    window.sessionStorage.setItem('rag-studio:refresh-token', 'legacy-session-secret')
    setAuthTokens({ access_token: 'a1', refresh_token: 'rt-local', expires_in: 600, persist: true })
    expect(window.localStorage.getItem('rag-studio:refresh-token')).toBeNull()
    expect(window.sessionStorage.getItem('rag-studio:refresh-token')).toBeNull()
    expect(getRefreshToken()).toBe('')
    clearAuthSession()
    expect(getRefreshToken()).toBe('')
  })

  it('refreshSession deduplicates concurrent calls via single-flight mutex with credentials include', async () => {
    const { refreshSession } = await import('../studio/auth-api')
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(
      () => new Promise((resolve) => {
        setTimeout(() => {
          resolve({
            ok: true,
            status: 200,
            json: async () => ({ access_token: 'new-access', expires_in: 600 }),
          })
        }, 15)
      }),
    )
    try {
      const [r1, r2, r3] = await Promise.all([refreshSession(), refreshSession(), refreshSession()])
      expect(fetchSpy).toHaveBeenCalledTimes(1)
      expect(fetchSpy.mock.calls[0][1]?.credentials).toBe('include')
      expect(r1.access_token).toBe('new-access')
      expect(r2.access_token).toBe('new-access')
      expect(r3.access_token).toBe('new-access')
    } finally {
      fetchSpy.mockRestore()
    }
  })

  it('ForgotPasswordPage redirects already-signed-in users away', () => {
    mockUseAuth.mockReturnValue({
      isAuthenticated: true,
      user: { user_id: 'u-1', email: 'alice@example.com', org_grants: ['org-1'] },
    })
    render(
      <MemoryRouter initialEntries={['/forgot-password']}>
        <Routes>
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/app/orgs/org-1/home" element={<div>Workspace Home</div>} />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByText('Workspace Home')).toBeInTheDocument()
  })
})
