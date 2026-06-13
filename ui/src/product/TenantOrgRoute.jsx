import { useLayoutEffect } from 'react'
import { Navigate, Outlet, useLocation, useParams } from 'react-router-dom'
import { buildTenantRoutes } from '../components/navigation/nav-routes'
import { useOrg } from '../context/OrgContext'
import { setActiveOrgIdCache } from '../lib/active-org-id'

/** Validates :orgId in URL, syncs X-Org-Id cache, and renders tenant child routes. */
export const TenantOrgRoute = () => {
  const { orgId } = useParams()
  const location = useLocation()
  const { organizations, isLoading, orgLoadError } = useOrg()

  useLayoutEffect(() => {
    if (orgId) {
      setActiveOrgIdCache(orgId)
    }
  }, [orgId])

  if (isLoading) {
    return (
      <p className="text-sm text-slate-500">
        Loading organization…
      </p>
    )
  }

  if (orgLoadError) {
    return (
      <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-4 text-sm text-red-900">
        <p className="font-semibold">Could not load organizations</p>
        <p className="mt-1 text-red-800">{orgLoadError}</p>
      </div>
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

  const allowed = organizations.some((org) => org.id === orgId)
  if (!allowed) {
    const fallbackId = organizations[0].id
    const target = buildTenantRoutes(fallbackId).home
    return <Navigate to={target} replace state={{ from: location.pathname }} />
  }

  return <Outlet />
}
