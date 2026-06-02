import PropTypes from 'prop-types'
import { useOrg } from '../context/OrgContext'

/** Block tenant routes until an organization is selected and cached for API headers. */
export const TenantOrgGate = ({ children }) => {
  const { organizations, activeOrgId, isLoading } = useOrg()

  if (isLoading) {
    return (
      <p className="text-sm text-slate-500">
        Loading organization…
      </p>
    )
  }

  if (!organizations.length) {
    return (
      <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-4 text-sm text-amber-900">
        <p className="font-semibold">No organization yet</p>
        <p className="mt-1 text-amber-800">
          Contact your administrator to provision your organization.
        </p>
      </div>
    )
  }

  if (!activeOrgId) {
    return (
      <p className="text-sm text-slate-500">
        Preparing organization context…
      </p>
    )
  }

  return children
}

TenantOrgGate.propTypes = {
  children: PropTypes.node.isRequired,
}
