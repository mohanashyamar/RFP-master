import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ForgotPasswordPage from './ForgotPasswordPage'

const mockNavigate = vi.fn()

vi.mock('../hooks/useSafeNavigate', () => ({
  useSafeNavigate: () => mockNavigate,
}))

vi.mock('../studio/auth-api', async () => {
  const actual = await vi.importActual('../studio/auth-api')
  return {
    ...actual,
    fetchAuthPublicConfig: vi.fn(),
    requestPasswordReset: vi.fn(),
    confirmPasswordReset: vi.fn(),
  }
})

import {
  confirmPasswordReset,
  fetchAuthPublicConfig,
  requestPasswordReset,
} from '../studio/auth-api'

describe('ForgotPasswordPage', () => {
  beforeEach(() => {
    mockNavigate.mockReset()
    requestPasswordReset.mockReset()
    confirmPasswordReset.mockReset()
  })

  afterEach(() => {
    cleanup()
  })

  it('shows a clear administrator notice when SMTP is not configured', async () => {
    fetchAuthPublicConfig.mockResolvedValue({
      email_delivery_configured: false,
      password_reset_enabled: false,
    })
    render(
      <MemoryRouter>
        <ForgotPasswordPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { name: 'Password reset unavailable' })).toBeInTheDocument()
    expect(screen.getByText(/SMTP/i)).toBeInTheDocument()
  })

  it('completes the two-step 6-digit OTP password reset when SMTP is configured', async () => {
    const user = userEvent.setup()
    fetchAuthPublicConfig.mockResolvedValue({
      email_delivery_configured: true,
      password_reset_enabled: true,
      password_policy: { min_length: 15, require_numbers: false, require_uppercase: false, require_special: false },
    })
    requestPasswordReset.mockResolvedValue({
      status: 'code_sent',
      message: 'If an account exists for that email, a 6-digit verification code has been sent.',
      resend_cooldown_seconds: 60,
    })
    confirmPasswordReset.mockResolvedValue({ status: 'password_reset' })

    render(
      <MemoryRouter initialEntries={['/forgot-password?email=alice%40example.com']}>
        <ForgotPasswordPage />
      </MemoryRouter>,
    )

    expect(await screen.findByLabelText('Email address')).toHaveValue('alice@example.com')
    await user.click(screen.getByRole('button', { name: 'Continue' }))

    expect(await screen.findByRole('heading', { name: 'Choose a new password' })).toBeInTheDocument()
    await user.type(screen.getByLabelText('6-digit verification code'), '774411')
    await user.type(screen.getByLabelText('New password'), 'brand-new-strong-passphrase-2026')
    await user.type(screen.getByLabelText('Re-enter new password'), 'brand-new-strong-passphrase-2026')
    await user.click(screen.getByRole('button', { name: 'Reset password' }))

    expect(confirmPasswordReset).toHaveBeenCalledWith({
      email: 'alice@example.com',
      code: '774411',
      newPassword: 'brand-new-strong-passphrase-2026',
    })
    expect(mockNavigate).toHaveBeenCalledWith('/login?reset=1&email=alice%40example.com', {
      replace: true,
      state: { resetSuccess: true },
    })
  })
})
