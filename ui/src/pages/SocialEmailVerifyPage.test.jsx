import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import SocialEmailVerifyPage from './SocialEmailVerifyPage'

vi.mock('../studio/auth-api', async () => {
  const actual = await vi.importActual('../studio/auth-api')
  return {
    ...actual,
    previewSocialEmailVerify: vi.fn(),
    sendSocialEmailOtp: vi.fn(),
    confirmSocialEmailOtp: vi.fn(),
  }
})

import {
  confirmSocialEmailOtp,
  previewSocialEmailVerify,
  sendSocialEmailOtp,
} from '../studio/auth-api'

describe('SocialEmailVerifyPage', () => {
  beforeEach(() => {
    previewSocialEmailVerify.mockReset()
    sendSocialEmailOtp.mockReset()
    confirmSocialEmailOtp.mockReset()
    window.history.replaceState(null, '', '/login/social/verify-email#token=verify-tok-1234567890')
  })

  afterEach(() => {
    cleanup()
    window.history.replaceState(null, '', '/')
  })

  it('captures email, sends OTP, and verifies the 6-digit code', async () => {
    const user = userEvent.setup()
    previewSocialEmailVerify.mockResolvedValue({
      provider: 'github',
      provider_label: 'GitHub',
      suggested_email: '',
    })
    sendSocialEmailOtp.mockResolvedValue({
      status: 'verification_required',
      email: 'dev@example.test',
      resend_cooldown_seconds: 60,
    })
    confirmSocialEmailOtp.mockResolvedValue({
      status: 'exchange_required',
      exchange_token: 'ex-123',
      return_to: '/app/home',
    })

    render(
      <MemoryRouter>
        <SocialEmailVerifyPage />
      </MemoryRouter>,
    )

    expect(await screen.findByRole('heading', { name: 'Finish GitHub sign-in' })).toBeInTheDocument()
    await user.type(screen.getByLabelText('Email address'), 'dev@example.test')
    await user.click(screen.getByRole('button', { name: 'Send verification code' }))

    expect(await screen.findByLabelText('6-digit verification code')).toBeInTheDocument()
    await user.type(screen.getByLabelText('6-digit verification code'), '654321')
    await user.click(screen.getByRole('button', { name: 'Verify & continue' }))

    expect(confirmSocialEmailOtp).toHaveBeenCalledWith({
      token: 'verify-tok-1234567890',
      email: 'dev@example.test',
      code: '654321',
    })
  })
})
