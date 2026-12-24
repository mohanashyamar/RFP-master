import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import SsoCallbackPage from './SsoCallbackPage'

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ loadProfile: vi.fn() }),
}))

describe('SsoCallbackPage', () => {
  it('explains a missing exchange token and links back to sign in', async () => {
    render(
      <MemoryRouter initialEntries={['/login/sso/callback']}>
        <SsoCallbackPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { name: 'SSO sign-in did not finish' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to sign in' })).toHaveAttribute('href', '/login')
  })
})
