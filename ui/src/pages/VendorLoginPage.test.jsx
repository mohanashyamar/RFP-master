import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import VendorLoginPage from './VendorLoginPage'

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    login: vi.fn(),
    loginVendor: vi.fn(),
    logout: vi.fn(),
    isAuthenticated: false,
    isLoading: false,
    user: null,
  }),
}))

describe('VendorLoginPage', () => {
  it('asks for an email when bootstrap sign-in is off', () => {
    render(
      <MemoryRouter>
        <VendorLoginPage />
      </MemoryRouter>,
    )
    expect(screen.getByLabelText('Email')).toBeInTheDocument()
    expect(screen.queryByLabelText('Email or bootstrap username')).not.toBeInTheDocument()
  })
})
