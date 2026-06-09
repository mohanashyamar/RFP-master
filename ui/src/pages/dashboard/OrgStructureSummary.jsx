import PropTypes from 'prop-types'
import { Link } from 'react-router-dom'
import { buildTenantRoutes } from '../../components/navigation/nav-routes'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { NAV } from '../../studio/copy'

export const OrgStructureSummary = ({ orgId, orgDisplayName }) => {
  const routes = buildTenantRoutes(orgId)
  const { data, isLoading } = useWorkspaceStructure(orgId)
  const nodes = data?.structure?.nodes || []
  const collections = nodes.filter((n) => n.type === 'collection' || n.project_id)
  const divisions = nodes.filter((n) => n.type === 'division').length
  const teams = nodes.filter((n) => n.type === 'team').length
  const issues = data?.issues?.length ?? 0

  if (isLoading) {
    return <p className="text-sm text-slate-500">Loading structure…</p>
  }

  return (
    <div className="text-sm text-slate-600 space-y-2">
      <p>
        <strong className="text-slate-800">{collections.length}</strong> libraries
        {divisions > 0 && (
          <>
            {' '}
            · <strong className="text-slate-800">{divisions}</strong> divisions
          </>
        )}
        {teams > 0 && (
          <>
            {' '}
            · <strong className="text-slate-800">{teams}</strong> teams
          </>
        )}
        {issues > 0 && (
          <span className="text-amber-700"> · {issues} validation issue{issues === 1 ? '' : 's'}</span>
        )}
      </p>
      <Link
        to={routes.organizationStructure}
        className="inline-flex text-indigo-600 font-medium hover:underline"
      >
        {NAV.manageStructure} — {orgDisplayName}
      </Link>
    </div>
  )
}

OrgStructureSummary.propTypes = {
  orgDisplayName: PropTypes.string.isRequired,
  orgId: PropTypes.string.isRequired,
}
