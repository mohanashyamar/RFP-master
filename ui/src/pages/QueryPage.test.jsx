import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import QueryPage from './QueryPage'

const abortStream = vi.fn()

vi.mock('../hooks/useTenantRoutes', async () => {
  const { buildTenantRoutes } = await import('../components/navigation/nav-routes')
  return { useTenantRoutes: () => buildTenantRoutes('org-a') }
})

vi.mock('../context/OrgContext', () => ({
  useOrg: () => ({ activeOrgId: 'org-a', organizations: [{ id: 'org-a', display_name: 'Org A' }] }),
}))

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ user: { user_id: 'u1', is_trial: false } }),
}))

vi.mock('../context/LibraryContext', () => ({
  useLibrary: () => ({ activeProjectId: 'lib-a', activeProjectDisplayName: 'Lib A' }),
}))

vi.mock('../hooks/useApiQuery', () => ({
  useHealth: () => ({ data: { db_ready: true } }),
  useWorkspaceStructure: () => ({
    data: { structure: { nodes: [{ id: 'n1', type: 'collection', project_id: 'lib-a' }] } },
  }),
}))

vi.mock('../studio/api', () => ({
  listProjects: vi.fn().mockResolvedValue({ projects: [], running_project_ids: ['lib-a'] }),
  listIngestFiles: vi.fn().mockResolvedValue({ files: [] }),
}))

vi.mock('../hooks/useQueryHistory', () => ({
  useQueryHistory: () => ({ history: [], pushQuery: vi.fn(), clearHistory: vi.fn() }),
}))

vi.mock('../hooks/useStreamAbort', () => ({
  useStreamAbort: () => ({
    beginStream: vi.fn(),
    endStream: vi.fn(),
    abortStream,
  }),
}))

vi.mock('./useQueryPageScope', () => ({
  useQueryPageScope: () => ({
    projectId: 'lib-a',
    setProjectId: vi.fn(),
    scopeNodeId: '',
    useScope: false,
    setUseScope: vi.fn(),
    handleScopeNodeChange: vi.fn(),
  }),
}))

vi.mock('./query-page-actions', () => ({
  runSearchOnly: vi.fn(),
  runGenerate: vi.fn(async ({ setGenerating }) => {
    setGenerating(true)
  }),
}))

describe('QueryPage Stop', () => {
  it('shows Stop while an answer is generating and aborts the stream', async () => {
    const user = userEvent.setup()
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <QueryPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await user.type(screen.getByLabelText('Question'), 'What are the support hours?')
    await user.click(screen.getByRole('button', { name: 'Generate answer' }))
    const stop = await screen.findByRole('button', { name: 'Stop' })
    await user.click(stop)
    expect(abortStream).toHaveBeenCalled()
  })
})
