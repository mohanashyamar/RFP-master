import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { LegacyTenantRedirect } from './LegacyTenantRedirect'

vi.mock('../context/OrgContext', () => ({
  useOrg: () => ({
    organizations: [{ id: 'org-a' }],
    isLoading: false,
  }),
}))

vi.mock('../lib/active-org-id', () => ({
  getActiveOrgId: () => 'org-a',
}))

describe('LegacyTenantRedirect', () => {
  it('sends the old query URL into the org-scoped search route', () => {
    render(
      <MemoryRouter initialEntries={['/app/query?q=hours']}>
        <Routes>
          <Route path="/app/query" element={<LegacyTenantRedirect target="query" />} />
          <Route path="/app/orgs/:orgId/query" element={<p>Search page</p>} />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByText('Search page')).toBeInTheDocument()
  })
})
