import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import LibraryOperate from './LibraryOperate'

const stopProject = vi.fn()

vi.mock('../../context/OrgContext', () => ({
  useOrg: () => ({ activeOrgId: 'org-a' }),
}))

vi.mock('../../hooks/useOrgRole', () => ({
  useOrgRole: () => ({ canWrite: true }),
}))

vi.mock('../../hooks/useTenantRoutes', () => ({
  useTenantRoutes: () => ({
    documentsWithProject: (projectId) => `/app/orgs/org-a/documents?filter_project_id=${projectId}`,
  }),
}))

vi.mock('../../hooks/useApiQuery', () => ({
  useWorkspaceStructure: () => ({ data: { structure: { nodes: [] } } }),
}))

vi.mock('../../studio/api', () => ({
  fetchCapabilities: vi.fn().mockResolvedValue({ llm_configured: false }),
  getProject: vi.fn().mockResolvedValue({ status: 'ready', project: {} }),
  getProjectRuntimeStatus: vi.fn().mockResolvedValue({ running: true }),
  startProject: vi.fn(),
  stopProject: (...args) => stopProject(...args),
  updateProject: vi.fn(),
}))

vi.mock('../../studio/builder-api', () => ({
  getLibraryDesign: vi.fn(),
  saveLibraryDesign: vi.fn(),
}))

vi.mock('../studio/StudioFilesStep', () => ({
  StudioFilesStep: () => null,
}))

vi.mock('../studio/StudioTryConnect', () => ({
  StudioTryConnect: () => null,
}))

vi.mock('./OperateGeneratePreview', () => ({
  OperateGeneratePreview: () => null,
}))

describe('LibraryOperate Stop', () => {
  beforeEach(() => {
    stopProject.mockReset()
    stopProject.mockResolvedValue({})
  })

  it('stops a running library', async () => {
    const user = userEvent.setup()
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <LibraryOperate projectId="lib-a" displayName="Lib A" includeConnect={false} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    const stop = await screen.findByRole('button', { name: 'Stop' })
    await user.click(stop)
    await waitFor(() => {
      expect(stopProject).toHaveBeenCalledWith('lib-a')
    })
  })
})
