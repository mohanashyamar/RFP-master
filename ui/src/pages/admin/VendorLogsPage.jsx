import LogPanel from '../../components/LogPanel'
import { PageHeader } from '../../components/PageHeader'

export const VendorLogsPage = () => (
  <div className="space-y-4">
    <PageHeader
      title="Logs"
      description="Live API and studio logs for platform administrators."
    />
    <LogPanel embedded />
  </div>
)
