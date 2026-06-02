import { NavLink, useLocation } from 'react-router-dom'
import { NAV } from '../../studio/copy'
import { TENANT_ROUTES } from './nav-routes'

const linkClass = (active) =>
  `px-3 py-1.5 text-sm rounded-lg ${
    active ? 'bg-indigo-600 text-white' : 'text-slate-600 hover:bg-slate-100'
  }`

export const TenantNav = () => {
  const { pathname } = useLocation()
  const homeActive = pathname.startsWith('/app/home')
  const orgActive = pathname.startsWith('/app/organization') || pathname.startsWith('/builder')
  const libActive = pathname.startsWith('/app/libraries') || pathname.startsWith('/libraries')
  const docsActive = pathname.startsWith('/app/documents')
  const searchActive = pathname.startsWith('/app/query') || pathname.startsWith('/query')
  const connectionActive = pathname.startsWith('/app/connection')

  return (
    <nav className="flex gap-1 flex-wrap justify-end" aria-label="Organization workspace">
      <NavLink to={TENANT_ROUTES.home} className={() => linkClass(homeActive)}>
        {NAV.home}
      </NavLink>
      <NavLink
        to={TENANT_ROUTES.organizationStructure}
        className={() => linkClass(orgActive)}
      >
        {NAV.organization}
      </NavLink>
      <NavLink to={TENANT_ROUTES.libraries} className={() => linkClass(libActive)}>
        {NAV.libraries}
      </NavLink>
      <NavLink to={TENANT_ROUTES.documents} className={() => linkClass(docsActive)}>
        {NAV.documents}
      </NavLink>
      <NavLink to={TENANT_ROUTES.search} className={() => linkClass(searchActive)}>
        {NAV.search}
      </NavLink>
      <NavLink to={TENANT_ROUTES.connection} className={() => linkClass(connectionActive)}>
        {NAV.connection}
      </NavLink>
    </nav>
  )
}
