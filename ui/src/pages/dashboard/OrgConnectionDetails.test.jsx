import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { OrgConnectionDetails } from './OrgConnectionDetails'

vi.mock('../../hooks/useApiQuery', () => ({
  useWorkspaceStructure: () => ({ data: { structure: { nodes: [] } } }),
}))

vi.mock('../../studio/org-api', () => ({
  loadOrgConnectionDetails: vi.fn().mockResolvedValue({
    org_id: 'org-a',
    display_name: 'Org A',
    chroma_collection: 'org-a-lib',
    project_ids: ['lib-a'],
    api: { search: '/api/organizations/org-a/search', generate: '/api/organizations/org-a/generate' },
  }),
}))

describe('OrgConnectionDetails', () => {
  it('labels the collection for users instead of the vector store', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <OrgConnectionDetails orgId="org-a" orgDisplayName="Org A" defaultOpen />
      </QueryClientProvider>,
    )
    expect(await screen.findByText('Search collection')).toBeInTheDocument()
    expect(screen.queryByText('Chroma collection')).not.toBeInTheDocument()
    expect(screen.getByText('org-a-lib')).toBeInTheDocument()
  })
})
