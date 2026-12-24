import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it } from 'vitest'
import { VisitorOnboarding } from './VisitorOnboarding'

describe('VisitorOnboarding', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('walks the visitor tour and links the sample documents', async () => {
    const user = userEvent.setup()
    render(
      <MemoryRouter>
        <VisitorOnboarding
          documentsTo="/app/orgs/demo/documents"
          askTo="/app/orgs/demo/query"
          userId="trial-1"
        />
      </MemoryRouter>,
    )
    expect(screen.getByText('Welcome. Try the sample workspace')).toBeInTheDocument()
    expect(screen.getByText('Quick tour, step 1 of 3')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open sample documents' })).toHaveAttribute(
      'href',
      '/app/orgs/demo/documents',
    )
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByText('Quick tour, step 2 of 3')).toBeInTheDocument()
  })
})
