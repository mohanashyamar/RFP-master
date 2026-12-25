import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, cleanup } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { TenantDocumentExplorer } from './TenantDocumentExplorer'

const mockGetStructure = vi.fn()
const mockFetchExplorerDocuments = vi.fn()
const mockFetchExplorerFacets = vi.fn()

vi.mock('../../context/OrgContext', () => ({
  useOrg: () => ({ activeOrgId: 'org-a', organizations: [{ id: 'org-a', display_name: 'Org A' }] }),
}))

vi.mock('../../context/LibraryContext', () => ({
  useLibrary: () => ({ activeProjectId: null, activeProjectDisplayName: null }),
}))

vi.mock('../../context/AuthContext', () => ({
  useAuth: () => ({ user: { user_id: 'u1' } }),
}))

vi.mock('../../hooks/useOrgRole', () => ({
  useOrgRole: () => ({ canWrite: true }),
}))

vi.mock('../../hooks/useApiQuery', () => ({
  useWorkspaceStructure: () => ({
    data: {
      structure: {
        nodes: [
          { id: 'root-a', type: 'organization', display_name: 'Org A' },
          { id: 'lib-a', type: 'collection', display_name: 'Lib A', project_id: 'proj-a' },
        ],
      },
    },
    error: null,
  }),
}))

vi.mock('../../studio/workspace-api', () => ({
  getStructure: (...args) => mockGetStructure(...args),
  fetchExplorerDocuments: (...args) => mockFetchExplorerDocuments(...args),
  fetchExplorerFacets: (...args) => mockFetchExplorerFacets(...args),
  deleteExplorerDocument: vi.fn(),
}))

describe('TenantDocumentExplorer', () => {
  afterEach(() => {
    cleanup()
  })

  beforeEach(() => {
    vi.clearAllMocks()
    mockFetchExplorerDocuments.mockResolvedValue({ total: 0, items: [] })
    mockFetchExplorerFacets.mockResolvedValue({ facets: {} })
  })

  it('rejects out-of-org filter_project_id locally without making cross-org structure calls', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/o/org-a/documents?filter_project_id=foreign-proj']}>
          <TenantDocumentExplorer />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(
      await screen.findByText('Library "foreign-proj" is not available in this organization.'),
    ).toBeInTheDocument()
    expect(mockGetStructure).not.toHaveBeenCalled()
    expect(mockFetchExplorerDocuments).not.toHaveBeenCalled()
  })
})
