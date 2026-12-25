import PropTypes from 'prop-types'
import { useInferenceStack } from '../context/InferenceStackContext'
import { PageHeader } from '../components/PageHeader'
import {
  DashboardIndexedDocuments,
  DashboardStatGrid,
} from './dashboard/DashboardSections'
import {
  API_OFFLINE_DEV_HINT,
  API_OFFLINE_MESSAGE,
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
      <p className="text-xs">{API_OFFLINE_MESSAGE}</p>
      {import.meta.env.DEV ? (
        <p className="text-xs mt-1">{API_OFFLINE_DEV_HINT}</p>
      ) : null}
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
        description="Deployment health and tenants on this server."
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
