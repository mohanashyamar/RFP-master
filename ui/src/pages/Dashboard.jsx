import PropTypes from 'prop-types'
import { useQuery } from '@tanstack/react-query'
import { useInferenceStack } from '../context/InferenceStackContext'
import { HomeOnboardingChecklist } from '../components/HomeOnboardingChecklist'
import {
  DashboardIndexedDocuments,
  DashboardStatGrid,
} from './dashboard/DashboardSections'
import {
  dashboardTitle,
  fetchDashboardStatus,
  isApiReachable,
} from './dashboard/dashboard-status'
import { OrganizationsPanel } from './dashboard/OrganizationsPanel'
import { VendorDeploymentSummary } from './dashboard/VendorDeploymentSummary'

function DashboardApiOfflineAlert({ show }) {
  if (!show) return null
  return (
    <div className="bg-amber-50 border border-amber-200 rounded-xl p-5 text-sm text-amber-800">
      <p className="font-semibold mb-1">API server is not running</p>
      <p className="text-xs">
        Run <code className="font-mono bg-amber-100 px-1 rounded">uvicorn api.main:app --host 0.0.0.0 --port 8000</code> from
        the project root, then refresh.
      </p>
    </div>
  )
}

DashboardApiOfflineAlert.propTypes = {
  show: PropTypes.bool.isRequired,
}

function Dashboard({ vendorMode = false }) {
  const { cfg: config } = useInferenceStack()

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['dashboard-status', vendorMode],
    queryFn: () => fetchDashboardStatus(vendorMode),
    refetchInterval: 30_000,
  })

  const health = data?.health ?? null
  const status = data?.status ?? null
  const loading = isLoading
  const loadError = error
    ? 'Cannot reach API. Start the server with: uvicorn api.main:app --host 0.0.0.0 --port 8000'
    : null

  const apiOk = isApiReachable(health)
  const dbOk = Boolean(health?.db_ready)
  const llmSet = Boolean(config?.LLM_PROVIDER && config?.LLM_MODEL)
  const showApiOffline = !loading && !apiOk

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold text-slate-800">
          {dashboardTitle(vendorMode)}
        </h2>
        <button
          type="button"
          onClick={() => refetch()}
          disabled={loading}
          className="text-xs text-indigo-500 hover:text-indigo-700 disabled:opacity-40 flex items-center gap-1"
        >
          <svg
            className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`}
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={2}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
            />
          </svg>
          Refresh
        </button>
      </div>

      {loadError && (
        <div className="bg-red-50 border border-red-200 rounded-lg px-4 py-3 text-sm text-red-700">
          {loadError}
        </div>
      )}

      {vendorMode ? (
        <VendorDeploymentSummary
          apiReachable={apiOk}
          loading={loading}
          llmConfigured={llmSet}
        />
      ) : (
        <DashboardStatGrid
          health={health}
          status={status}
          apiOk={apiOk}
          dbOk={dbOk}
          llmSet={llmSet}
        />
      )}

      {vendorMode && <HomeOnboardingChecklist />}

      {vendorMode && <OrganizationsPanel />}

      {!vendorMode && <DashboardIndexedDocuments sourceFiles={status?.source_files} />}

      <DashboardApiOfflineAlert show={showApiOffline} />
    </div>
  )
}

Dashboard.propTypes = {
  vendorMode: PropTypes.bool,
}

export default Dashboard
