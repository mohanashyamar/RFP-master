import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { VendorDeploymentSummary } from './VendorDeploymentSummary'

vi.mock('../../context/OrgContext', () => ({
  useOrg: () => ({ organizations: [] }),
}))

vi.mock('../../studio/api', () => ({
  fetchCapabilities: vi.fn().mockResolvedValue({ manager_cache_max: 3 }),
}))

describe('VendorDeploymentSummary', () => {
  it('hides stack URLs unless developer inference UI is enabled', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <VendorDeploymentSummary apiReachable loading={false} llmConfigured={false} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText('Reachable')).toBeInTheDocument()
    expect(screen.queryByText('Stack URLs')).not.toBeInTheDocument()
  })
})
