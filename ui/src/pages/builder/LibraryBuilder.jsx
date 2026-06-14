import PropTypes from 'prop-types'
import { LibraryPipelineCanvas } from './pipeline/LibraryPipelineCanvas'
import { useTenantRoutes } from '../../hooks/useTenantRoutes'
import { useSafeNavigate } from '../../hooks/useSafeNavigate'
import { sanitizeInternalPath } from '../../lib/safe-internal-path'
import { NAV } from '../../studio/copy'

export const LibraryBuilder = ({ projectId, displayName, onDirtyChange }) => {
  const routes = useTenantRoutes()
  const navigate = useSafeNavigate(routes.libraries)

  const breadcrumbItems = projectId
    ? [
        { id: 'organization', label: NAV.organization, href: routes.organizationStructure },
        { id: projectId, label: displayName || projectId },
      ]
    : []

  const handleBreadcrumbNavigate = (item) => {
    if (item.href) {
      navigate(sanitizeInternalPath(item.href, routes.libraries))
    }
  }

  return (
    <LibraryPipelineCanvas
      projectId={projectId}
      displayName={displayName}
      breadcrumbItems={breadcrumbItems}
      onBreadcrumbNavigate={handleBreadcrumbNavigate}
      onDirtyChange={onDirtyChange}
    />
  )
}

LibraryBuilder.propTypes = {
  projectId: PropTypes.string,
  displayName: PropTypes.string,
  onDirtyChange: PropTypes.func,
}
