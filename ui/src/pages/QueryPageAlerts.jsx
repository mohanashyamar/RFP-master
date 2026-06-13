import PropTypes from 'prop-types'
import { Link } from 'react-router-dom'

const statusCopyPropType = PropTypes.shape({
  className: PropTypes.string,
  title: PropTypes.string,
  body: PropTypes.string,
})

export const QueryPageAlerts = ({
  kbReady,
  staleMetadataInOrg,
  staleMetadataCopy,
  useScope,
  orgStructureIncomplete,
  unplacedCopy,
  routes,
}) => (
  <>
    {!kbReady && (
      <output className="block text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-3">
        Knowledge base is not ready. Index documents under Libraries before asking questions.
      </output>
    )}
    {kbReady && staleMetadataInOrg && (
      <output className={`block text-sm border rounded-lg p-3 ${staleMetadataCopy.className}`}>
        <p className="font-medium">{staleMetadataCopy.title}</p>
        <p className="mt-1 opacity-90">{staleMetadataCopy.body}</p>
      </output>
    )}
    {kbReady && useScope && orgStructureIncomplete && (
      <output className={`block text-sm border rounded-lg p-3 ${unplacedCopy.className}`}>
        <p className="font-medium">{unplacedCopy.title}</p>
        <p className="mt-1 opacity-90">{unplacedCopy.body}</p>
        <Link
          to={routes.organizationStructure}
          className="inline-block mt-2 text-sm font-medium text-amber-900 underline"
        >
          Open structure canvas
        </Link>
      </output>
    )}
  </>
)

QueryPageAlerts.propTypes = {
  kbReady: PropTypes.bool.isRequired,
  staleMetadataInOrg: PropTypes.bool.isRequired,
  staleMetadataCopy: statusCopyPropType.isRequired,
  useScope: PropTypes.bool.isRequired,
  orgStructureIncomplete: PropTypes.bool.isRequired,
  unplacedCopy: statusCopyPropType.isRequired,
  routes: PropTypes.shape({
    organizationStructure: PropTypes.string.isRequired,
  }).isRequired,
}
