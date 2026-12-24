import { useLocation } from 'react-router-dom'
import { TenantSidebar } from '../components/navigation/AppSidebar'
import { TenantSupportBanner } from '../components/navigation/TenantSupportBanner'
import { isCanvasLayoutPath, isWideLayoutPath } from '../components/navigation/nav-routes'
import { useAuth } from '../context/AuthContext'
import { useOrg } from '../context/OrgContext'
import { useOrgRole } from '../hooks/useOrgRole'
import { useTenantRoutes } from '../hooks/useTenantRoutes'
import { AppShell } from './AppShell'

export const TenantLayout = () => {
  const { pathname } = useLocation()
  const { organizations, activeOrgId } = useOrg()
  const { isPlatformAdmin, user } = useAuth()
  const routes = useTenantRoutes()
  const role = useOrgRole(activeOrgId)
  const activeOrg = organizations.find((org) => org.id === activeOrgId)
  const showAdmin = role.isOrgAdmin || role.canManageMembers || role.canManageSettings || role.canManageIngest
  const canvas = isCanvasLayoutPath(pathname)
  const wide = isWideLayoutPath(pathname)

  const mainClass = (() => {
    if (canvas) return 'flex min-h-0 w-full flex-1 flex-col px-4 pt-4 sm:px-6'
    if (wide) return 'w-full px-4 py-6 sm:px-6'
    return 'mx-auto w-full max-w-6xl px-4 py-6 sm:px-6'
  })()

  return (
    <AppShell
      subtitle={activeOrg ? activeOrg.display_name : 'Organization workspace'}
      sidebar={(
        <TenantSidebar
          routes={routes}
          showAdmin={showAdmin}
          canManageMembers={role.canManageMembers}
          canManageSettings={role.canManageSettings}
          canManageIngest={role.canManageIngest}
          showGuidedSetup={!user?.is_trial && role.canManageStructure}
        />
      )}
      mainClass={mainClass}
      banner={
        isPlatformAdmin ? (
          <TenantSupportBanner />
        ) : user?.is_trial ? (
          <p className="border-b border-indigo-100 bg-indigo-50 px-4 py-2 text-sm text-indigo-900">
            Trial session: read-only sample workspace. Uploads and settings are turned off.
          </p>
        ) : null
      }
    />
  )
}
