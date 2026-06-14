import { NavLink, Outlet } from 'react-router-dom'
import { useTenantRoutes } from '../../hooks/useTenantRoutes'
import { NAV, ORG_TABS } from '../../studio/copy'
import { studioNavTabClass } from '../../lib/studio-nav-tabs'
import { OrganizationStructureProvider } from './OrganizationStructureContext'

const tabClass = studioNavTabClass

export const OrganizationLayout = () => {
  const routes = useTenantRoutes()
  const orgTabRoutes = {
    structure: routes.organizationStructure,
    infrastructure: routes.organizationInfrastructure,
  }

  return (
    <OrganizationStructureProvider>
      <div className="w-full flex flex-col flex-1 min-h-0">
        <div className="mb-2 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold text-slate-900">{NAV.organization}</h2>
            <p className="text-sm text-slate-600 mt-0.5">
              Divisions, teams, and collections define scope for search and ingest.
            </p>
          </div>
          <nav className="flex flex-wrap gap-1 shrink-0" aria-label="Organization sections">
            {ORG_TABS.map((tab) => (
              <NavLink
                key={tab.id}
                to={orgTabRoutes[tab.path] ?? routes.organizationStructure}
                className={tabClass}
              >
                {tab.label}
              </NavLink>
            ))}
          </nav>
        </div>
        <main className="flex-1 min-w-0 min-h-0 flex flex-col">
          <Outlet />
        </main>
      </div>
    </OrganizationStructureProvider>
  )
}
