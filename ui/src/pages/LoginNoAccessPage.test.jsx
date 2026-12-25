import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import LoginNoAccessPage from './LoginNoAccessPage'
import LoginWelcomePage from './LoginWelcomePage'

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    isAuthenticated: false,
    isLoading: false,
    user: null,
    startTrial: vi.fn(),
    logout: vi.fn(),
  }),
}))

vi.mock('../studio/auth-api', () => ({
  fetchTrialStatus: vi.fn().mockResolvedValue({ enabled: false }),
  fetchAuthPublicConfig: vi.fn().mockResolvedValue({ self_signup_enabled: true }),
}))

describe('LoginNoAccessPage', () => {
  it('sends an unsigned visitor to sign in', async () => {
    render(
      <MemoryRouter initialEntries={['/login/no-access']}>
        <Routes>
          <Route path="/login/no-access" element={<LoginNoAccessPage />} />
          <Route path="/login/welcome" element={<LoginWelcomePage />} />
          <Route path="/login" element={<p>Sign in form</p>} />
        </Routes>
      </MemoryRouter>,
    )
    expect(await screen.findByText('Sign in form')).toBeInTheDocument()
    expect(screen.queryByText(/no organization workspace access/i)).not.toBeInTheDocument()
  })
})
