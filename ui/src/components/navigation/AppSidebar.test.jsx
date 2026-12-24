import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { TenantSidebar } from './AppSidebar'
import { buildTenantRoutes } from './nav-routes'

const routes = buildTenantRoutes('org-a')

const renderSidebar = (props) =>
  render(
    <MemoryRouter>
      <TenantSidebar routes={routes} {...props} />
    </MemoryRouter>,
  )

describe('TenantSidebar', () => {
  it('groups Ask, Knowledge, and Connect for a member', () => {
    renderSidebar({ showAdmin: false })
    expect(screen.getAllByText('Ask').length).toBeGreaterThan(0)
    expect(screen.getByText('Knowledge')).toBeInTheDocument()
    expect(screen.getByText('Connect')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ask' })).toHaveAttribute('href', '/app/orgs/org-a/query')
    expect(screen.getByRole('link', { name: 'Libraries' })).toHaveAttribute(
      'href',
      '/app/orgs/org-a/libraries',
    )
    expect(screen.queryByText('Admin')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Members & roles' })).not.toBeInTheDocument()
  })

  it('shows only the admin links the role can use', () => {
    renderSidebar({
      showAdmin: true,
      canManageMembers: true,
      canManageSettings: false,
      canManageIngest: true,
    })
    expect(screen.getByText('Admin')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Members & roles' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ingest & connectors' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Security & SSO' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Models & retrieval' })).not.toBeInTheDocument()
  })
})
