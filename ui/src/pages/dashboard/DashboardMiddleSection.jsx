import PropTypes from 'prop-types'
import { VendorDeploymentSummary } from './VendorDeploymentSummary'
import { StackUrlsCard } from './StackUrlsCard'
import { showDevInference } from '../../lib/product-mode'

export function DashboardMiddleSection({ vendorMode, apiOk, loading, llmSet }) {
  if (vendorMode) {
    return (
      <VendorDeploymentSummary
        apiReachable={apiOk}
        loading={loading}
        llmConfigured={llmSet}
      />
    )
  }
  if (showDevInference) {
    return <StackUrlsCard />
  }
  return null
}

DashboardMiddleSection.propTypes = {
  vendorMode: PropTypes.bool.isRequired,
  apiOk: PropTypes.bool.isRequired,
  loading: PropTypes.bool.isRequired,
  llmSet: PropTypes.bool.isRequired,
}
