import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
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
    fetchTrialStatus: vi.fn(),
    fetchSocialProviders: vi.fn(),
  }
})

vi.mock('../lib/org-admin-api', () => ({
  getSsoStatus: vi.fn().mockResolvedValue({ enabled: false }),
}))

import { fetchSocialProviders, fetchTrialStatus } from '../studio/auth-api'

describe('LoginPage', () => {
  beforeEach(() => {
    login.mockReset()
    startTrial.mockReset()
    fetchTrialStatus.mockResolvedValue({ enabled: false })
    fetchSocialProviders.mockResolvedValue({ providers: [] })
  })

  it('renders email and password sign-in', async () => {
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { name: 'RAG Studio' })).toBeInTheDocument()
    expect(screen.getByLabelText('Email address')).toBeInTheDocument()
    expect(screen.getByLabelText('Password')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Try the demo' })).not.toBeInTheDocument()
    })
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
})
