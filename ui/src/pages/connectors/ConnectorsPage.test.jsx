import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi, beforeEach } from 'vitest'
import ConnectorsPage from './ConnectorsPage'

const mockApi = vi.hoisted(() => ({
  listProjectConnectors: vi.fn(),
  createProjectConnector: vi.fn(),
  updateProjectConnector: vi.fn(),
  deleteProjectConnector: vi.fn(),
  testProjectConnector: vi.fn(),
  syncProjectConnector: vi.fn(),
  listProjectConnectorSyncs: vi.fn(),
}))

vi.mock('../../studio/connectors-api', () => mockApi)
vi.mock('../../context/OrgContext', () => ({
  useOrg: () => ({ activeOrgId: 'org-1', organizations: [{ id: 'org-1', display_name: 'Org 1' }] }),
}))
vi.mock('../../context/LibraryContext', () => ({
  useLibrary: () => ({ activeProjectId: 'proj-1' }),
}))
vi.mock('../../hooks/useApiQuery', () => ({
  useWorkspaceStructure: () => ({
    data: {
      structure: {
        nodes: [{ id: 'n1', name: 'Engineering Docs', project_id: 'proj-1' }],
      },
    },
  }),
}))
vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}))

const renderPage = () => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <MemoryRouter>
      <QueryClientProvider client={qc}>
        <ConnectorsPage />
      </QueryClientProvider>
    </MemoryRouter>,
  )
}

describe('ConnectorsPage', () => {
  afterEach(() => {
    cleanup()
  })

  beforeEach(() => {
    vi.clearAllMocks()
    mockApi.listProjectConnectors.mockResolvedValue({
      connectors: [
        {
          connector_id: 'conn_1',
          connector_type: 'google_drive',
          name: 'Eng Drive',
          config: { folder_id: 'f-1' },
          credentials_masked: { access_token: '••••1234' },
          has_credentials: true,
          enabled: true,
          sync_interval_minutes: 30,
          last_sync_status: 'completed',
          last_sync_at: '2026-12-25T10:00:00Z',
        },
      ],
      total: 1,
    })
    mockApi.testProjectConnector.mockResolvedValue({ ok: true, message: 'Connected!' })
    mockApi.syncProjectConnector.mockResolvedValue({
      run_id: 'sync_1',
      status: 'completed',
      full_sync: false,
      items_added: 3,
      items_updated: 1,
      items_skipped: 2,
      items_deleted: 0,
      duration_ms: 145,
    })
    mockApi.listProjectConnectorSyncs.mockResolvedValue({
      runs: [
        {
          run_id: 'sync_1',
          status: 'completed',
          full_sync: false,
          items_added: 3,
          items_updated: 1,
          items_skipped: 2,
          items_deleted: 0,
          duration_ms: 145,
        },
      ],
      total: 1,
    })
    mockApi.createProjectConnector.mockResolvedValue({ connector_id: 'conn_2' })
    mockApi.deleteProjectConnector.mockResolvedValue({ deleted: true })
  })

  it('renders existing connectors, tests connection, syncs, and opens sync history', async () => {
    renderPage()
    expect(await screen.findByText('Eng Drive')).toBeInTheDocument()
    expect(screen.getByText('Google Drive')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Test' }))
    await waitFor(() =>
      expect(mockApi.testProjectConnector).toHaveBeenCalledWith('proj-1', 'conn_1', 'org-1'),
    )

    fireEvent.click(screen.getByRole('button', { name: 'Sync now' }))
    await waitFor(() =>
      expect(mockApi.syncProjectConnector).toHaveBeenCalledWith(
        'proj-1',
        'conn_1',
        { fullSync: false },
        'org-1',
      ),
    )

    fireEvent.click(screen.getByRole('button', { name: 'View sync history' }))
    expect(await screen.findByText('145 ms')).toBeInTheDocument()
  })

  it('creates a new Web Crawler connector via the modal', async () => {
    renderPage()
    await screen.findByText('Eng Drive')

    fireEvent.click(screen.getByRole('button', { name: 'Add connector' }))
    fireEvent.change(screen.getByLabelText('Connector Type'), {
      target: { value: 'web_crawler' },
    })
    fireEvent.change(screen.getByLabelText('Connector Name'), {
      target: { value: 'Public Docs Site' },
    })
    fireEvent.change(screen.getByLabelText('Start URL'), {
      target: { value: 'https://docs.example.com/' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Create connector' }))

    await waitFor(() =>
      expect(mockApi.createProjectConnector).toHaveBeenCalledWith(
        'proj-1',
        expect.objectContaining({
          connector_type: 'web_crawler',
          name: 'Public Docs Site',
          config: expect.objectContaining({ start_url: 'https://docs.example.com/' }),
        }),
        'org-1',
      ),
    )
  })

  it('deletes a connector', async () => {
    renderPage()
    await screen.findByText('Eng Drive')
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    await waitFor(() =>
      expect(mockApi.deleteProjectConnector).toHaveBeenCalledWith('proj-1', 'conn_1', 'org-1'),
    )
  })
})
