import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import SocialLinkPage from './SocialLinkPage'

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
    previewSocialLink: vi.fn(),
    confirmSocialLink: vi.fn(),
  }
})

import { confirmSocialLink, previewSocialLink } from '../studio/auth-api'

describe('SocialLinkPage', () => {
  beforeEach(() => {
    loadProfile.mockReset()
    mockNavigate.mockReset()
    previewSocialLink.mockReset()
    confirmSocialLink.mockReset()
    window.history.replaceState(null, '', '/login/social/link#token=link-tok-1234567890')
  })

  afterEach(() => {
    cleanup()
    window.history.replaceState(null, '', '/')
  })

  it('previews the pending social link and confirms with password', async () => {
    const user = userEvent.setup()
    previewSocialLink.mockResolvedValue({
      provider: 'google',
      provider_label: 'Google',
      email: 'alice@example.test',
    })
    confirmSocialLink.mockResolvedValue({
      access_token: 'acc',
      refresh_token: 'ref',
      return_to: '/app/orgs/acme/query',
    })
    loadProfile.mockResolvedValue({ id: 'u1', org_grants: ['acme'] })

    render(
      <MemoryRouter>
        <SocialLinkPage />
      </MemoryRouter>,
    )

    expect(await screen.findByRole('heading', { name: 'Link Google to your account' })).toBeInTheDocument()
    expect(screen.getByText('alice@example.test')).toBeInTheDocument()

    await user.type(screen.getByLabelText('Existing password'), 'my-existing-password')
    await user.click(screen.getByRole('button', { name: 'Confirm & link Google' }))

    expect(confirmSocialLink).toHaveBeenCalledWith({
      token: 'link-tok-1234567890',
      password: 'my-existing-password',
      mfaCode: '',
    })
    expect(mockNavigate).toHaveBeenCalledWith('/app/orgs/acme/query', { replace: true })
  })
})
