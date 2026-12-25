import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import LoginWelcomePage from './LoginWelcomePage'

const loadProfile = vi.fn()
const mockNavigate = vi.fn()

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    isAuthenticated: true,
    isLoading: false,
    user: { email: 'new@example.test', org_grants: [] },
    startTrial: vi.fn(),
    loadProfile,
    logout: vi.fn(),
  }),
}))

vi.mock('../hooks/useSafeNavigate', () => ({
  useSafeNavigate: () => mockNavigate,
}))

vi.mock('../studio/auth-api', async () => {
  const actual = await vi.importActual('../studio/auth-api')
  return {
    ...actual,
    fetchTrialStatus: vi.fn(),
    fetchAuthPublicConfig: vi.fn(),
    createFirstWorkspace: vi.fn(),
  }
})

import {
  createFirstWorkspace,
  fetchAuthPublicConfig,
  fetchTrialStatus,
} from '../studio/auth-api'

describe('LoginWelcomePage', () => {
  beforeEach(() => {
    loadProfile.mockReset()
    mockNavigate.mockReset()
    createFirstWorkspace.mockReset()
    fetchTrialStatus.mockResolvedValue({ enabled: false })
    fetchAuthPublicConfig.mockResolvedValue({ self_signup_enabled: true })
  })

  afterEach(() => {
    cleanup()
  })

  it('lets an empty-org user create their first workspace and navigates into it', async () => {
    const user = userEvent.setup()
    createFirstWorkspace.mockResolvedValue({
      status: 'authenticated',
      org_id: 'new-ws-123',
      workspace_name: 'My Labs',
    })
    loadProfile.mockResolvedValue({ email: 'new@example.test', org_grants: ['new-ws-123'] })

    render(
      <MemoryRouter>
        <LoginWelcomePage />
      </MemoryRouter>,
    )

    await user.type(screen.getByLabelText(/Workspace name/i), 'My Labs')
    await user.click(screen.getByRole('button', { name: 'Create my workspace' }))

    expect(createFirstWorkspace).toHaveBeenCalledWith({
      workspaceType: 'personal',
      workspaceName: 'My Labs',
      companyName: '',
    })
    expect(mockNavigate).toHaveBeenCalledWith('/app/orgs/new-ws-123/home', { replace: true })
  })
})
