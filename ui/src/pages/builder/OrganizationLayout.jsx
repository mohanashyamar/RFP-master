import { NavLink, Outlet } from 'react-router-dom'
import { TENANT_ROUTES } from '../../components/navigation/nav-routes'
import { NAV, ORG_TABS } from '../../studio/copy'

const ORG_TAB_ROUTES = {
  structure: TENANT_ROUTES.organizationStructure,
  infrastructure: TENANT_ROUTES.organizationInfrastructure,
}

const navClass = ({ isActive }) =>
  `block px-3 py-2 rounded-lg text-sm ${
    isActive ? 'bg-indigo-50 text-indigo-800 font-medium' : 'text-slate-700 hover:bg-slate-100'
  }`

export const OrganizationLayout = () => (
  <div className="w-full">
    <div className="mb-4">
      <h2 className="text-lg font-semibold text-slate-900">{NAV.organization}</h2>
      <p className="text-sm text-slate-600 mt-1">
        Structure (divisions, teams, collections) and organization defaults for libraries.
      </p>
    </div>
    <div className="flex flex-col sm:flex-row gap-6">
      <aside className="sm:w-44 shrink-0">
        <nav className="space-y-1" aria-label="Organization sections">
          {ORG_TABS.map((tab) => (
            <NavLink
              key={tab.id}
              to={ORG_TAB_ROUTES[tab.path] ?? TENANT_ROUTES.organizationStructure}
              className={navClass}
            >
              {tab.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="flex-1 min-w-0">
        <Outlet />
      </main>
    </div>
  </div>
)
