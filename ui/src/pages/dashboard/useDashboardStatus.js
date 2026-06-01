import { useQuery } from '@tanstack/react-query'
import { fetchDashboardStatus } from './dashboard-status'

const DASHBOARD_REFETCH_MS = 30000

export function useDashboardStatus(vendorMode) {
  return useQuery({
    queryKey: ['dashboard-status', vendorMode],
    queryFn: () => fetchDashboardStatus(vendorMode),
    refetchInterval: DASHBOARD_REFETCH_MS,
  })
}
