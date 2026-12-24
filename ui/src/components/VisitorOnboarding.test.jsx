import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { VisitorOnboarding } from './VisitorOnboarding'

describe('VisitorOnboarding', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    cleanup()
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

  it('uses organization wording for a member', () => {
    render(
      <MemoryRouter>
        <VisitorOnboarding
          documentsTo="/app/orgs/org-a/documents"
          askTo="/app/orgs/org-a/query"
          userId="member-1"
          audience="member"
        />
      </MemoryRouter>,
    )
    expect(screen.getByText('Get started')).toBeInTheDocument()
    expect(screen.getByText('Start with a library. Open its documents to see what is indexed.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open documents' })).toHaveAttribute(
      'href',
      '/app/orgs/org-a/documents',
    )
    expect(screen.getByRole('link', { name: 'Ask a question' })).toHaveAttribute(
      'href',
      '/app/orgs/org-a/query',
    )
    expect(screen.queryByText(/sample handbook/i)).not.toBeInTheDocument()
  })
})
