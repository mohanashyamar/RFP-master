import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, cleanup } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { TenantHomePage } from './TenantHomePage'

const mockUseWorkspaceStructure = vi.fn()

vi.mock('../../context/OrgContext', () => ({
  useOrg: () => ({
    organizations: [{ id: 'org-demo', display_name: 'Demo Org', status: 'ready' }],
    activeOrgId: 'org-demo',
  }),
}))

vi.mock('../../context/LibraryContext', () => ({
  useLibrary: () => ({ activeProjectId: 'rag-studio-demo', activeProjectDisplayName: 'Sample handbook' }),
}))

vi.mock('../../context/AuthContext', () => ({
  useAuth: () => ({ user: { user_id: 'u1', is_trial: false } }),
}))

vi.mock('../../hooks/useOrgRole', () => ({
  useOrgRole: () => ({ canManageStructure: false }),
}))

vi.mock('../../hooks/useTenantRoutes', () => ({
  useTenantRoutes: () => ({
    search: '/o/org-demo/ask',
    documents: '/o/org-demo/documents',
    libraries: '/o/org-demo/libraries',
    libraryDocuments: (pid) => `/o/org-demo/libraries/${pid}/documents`,
  }),
}))

vi.mock('../../hooks/useApiQuery', () => ({
  useWorkspaceStructure: (...args) => mockUseWorkspaceStructure(...args),
}))

vi.mock('../../studio/api', () => ({
  listProjects: vi.fn().mockResolvedValue({
    running_project_ids: ['rag-studio-demo'],
    projects: [
      { project_id: 'rag-studio-demo', has_index: true, indexed_chunks: 3 },
      { project_id: 'single-lib', has_index: true, indexed_chunks: 1 },
    ],
  }),
}))

vi.mock('../../studio/workspace-api', () => ({
  fetchOrganizationStats: vi.fn().mockResolvedValue({
    org_id: 'org-demo',
    chunk_count: 4,
    collection_count: 2,
    chunk_quota: 100,
    quota_utilization_pct: 4,
  }),
}))

const renderHome = () => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <TenantHomePage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('TenantHomePage', () => {
  afterEach(() => {
    cleanup()
  })

  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('product-query-rag-studio-demo', JSON.stringify(['What is the warranty?']))
    localStorage.setItem('product-query-foreign-org-lib', JSON.stringify(['Secret other org question']))
    mockUseWorkspaceStructure.mockReturnValue({
      data: {
        structure: {
          nodes: [
            { id: 'node-1', display_name: 'Sample handbook', project_id: 'rag-studio-demo' },
            { id: 'node-2', display_name: 'Single chunk lib', project_id: 'single-lib' },
          ],
        },
      },
      isError: false,
      error: null,
    })
  })

  it('pluralizes chunk counts, displays org quota stats, scopes recent questions, and links with ?q=', async () => {
    renderHome()

    expect(await screen.findByText('3 chunks indexed')).toBeInTheDocument()
    expect(await screen.findByText('1 chunk indexed')).toBeInTheDocument()
    expect(await screen.findByText('4 chunks / 100 quota (4%)')).toBeInTheDocument()

    const link = screen.getByRole('link', { name: 'What is the warranty?' })
    expect(link.getAttribute('href')).toBe('/o/org-demo/ask?q=What%20is%20the%20warranty%3F')
    expect(screen.queryByText('Secret other org question')).not.toBeInTheDocument()
  })

  it('does not leak foreign org localStorage questions when org has no libraries yet', () => {
    mockUseWorkspaceStructure.mockReturnValue({
      data: { structure: { nodes: [] } },
      isError: false,
      error: null,
    })
    renderHome()
    expect(screen.queryByText('Secret other org question')).not.toBeInTheDocument()
    expect(screen.queryByText('What is the warranty?')).not.toBeInTheDocument()
  })

  it('shows an error alert when workspace structure fails to load', () => {
    mockUseWorkspaceStructure.mockReturnValue({
      data: undefined,
      isError: true,
      error: new Error('Structure service unavailable'),
    })
    renderHome()
    expect(screen.getByRole('alert')).toHaveTextContent('Structure service unavailable')
  })
})
