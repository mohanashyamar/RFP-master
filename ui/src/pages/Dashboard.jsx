import PropTypes from 'prop-types'
import { useInferenceStack } from '../context/InferenceStackContext'
import { HomeOnboardingChecklist } from '../components/HomeOnboardingChecklist'
import { PageHeader } from '../components/PageHeader'
import {
  DashboardIndexedDocuments,
  DashboardStatGrid,
} from './dashboard/DashboardSections'
import {
  dashboardTitle,
  isApiReachable,
  resolveDashboardLoadError,
} from './dashboard/dashboard-status'
import { OrganizationsPanel } from './dashboard/OrganizationsPanel'
import { DashboardMiddleSection } from './dashboard/DashboardMiddleSection'
import { DashboardRefreshButton } from './dashboard/DashboardRefreshButton'
import { useDashboardStatus } from './dashboard/useDashboardStatus'

function DashboardApiOfflineAlert({ show }) {
  if (!show) {
    return null
  }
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
  const { data, isLoading, error, refetch } = useDashboardStatus(vendorMode)

  const health = data?.health ?? null
  const status = data?.status ?? null
  const loading = isLoading
  const loadError =
    resolveDashboardLoadError(error)
    || resolveDashboardLoadError(data?.statusError)

  const apiOk = isApiReachable(health)
  const dbOk = Boolean(health?.db_ready)
  const llmSet = Boolean(config?.LLM_PROVIDER && config?.LLM_MODEL)
  const showApiOffline = !loading && !apiOk

  return (
    <div className="space-y-6">
      <PageHeader
        title={dashboardTitle(vendorMode)}
        description="Deployment health, tenants, and setup for this server."
        actions={<DashboardRefreshButton loading={loading} onRefresh={() => refetch()} />}
      />

      {loadError && (
        <div className="bg-red-50 border border-red-200 rounded-lg px-4 py-3 text-sm text-red-700">
          {loadError}
        </div>
      )}

      <DashboardMiddleSection
        vendorMode={vendorMode}
        apiOk={apiOk}
        loading={loading}
        llmSet={llmSet}
      />

      {!vendorMode && (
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
