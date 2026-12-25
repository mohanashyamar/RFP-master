import { NavLink, useLocation } from 'react-router-dom'
import { NAV } from '../../studio/copy'
import { parseRouteOrgId } from './nav-routes'
import { useTenantRoutes } from '../../hooks/useTenantRoutes'
import { useActiveNavScroll } from './useActiveNavScroll'

const linkClass = (active) =>
  `shrink-0 whitespace-nowrap px-3 py-1.5 text-sm rounded-lg ${
    active ? 'bg-indigo-600 text-white' : 'text-slate-600 hover:bg-slate-100'
  }`

export const TenantNav = () => {
  const { pathname } = useLocation()
  const routes = useTenantRoutes()
  const orgPrefix = `/app/orgs/${encodeURIComponent(parseRouteOrgId(pathname) || '_')}`
  const homeActive = pathname.startsWith(`${orgPrefix}/home`)
  const orgActive = pathname.includes('/organization')
  const libActive = pathname.includes('/libraries')
  const docsActive = pathname.includes('/documents')
  const searchActive = pathname.includes('/query')
  const evalActive = pathname.includes('/evaluations')
  const connectorsActive = pathname.includes('/connectors')
  const connectionActive = pathname.includes('/connection')
  const navRef = useActiveNavScroll(pathname)

  return (
    <nav ref={navRef} className="flex flex-nowrap gap-1 overflow-x-auto max-w-full" aria-label="Organization workspace">
      <NavLink to={routes.home} className={() => linkClass(homeActive)}>
        {NAV.home}
      </NavLink>
      <NavLink
        to={routes.organizationStructure}
        className={() => linkClass(orgActive)}
      >
        {NAV.organization}
      </NavLink>
      <NavLink to={routes.libraries} className={() => linkClass(libActive)}>
        {NAV.libraries}
      </NavLink>
      <NavLink to={routes.documents} className={() => linkClass(docsActive)}>
        {NAV.documents}
      </NavLink>
      <NavLink to={routes.search} className={() => linkClass(searchActive)}>
        {NAV.search}
      </NavLink>
      <NavLink to={routes.evaluations} className={() => linkClass(evalActive)}>
        {NAV.evaluations}
      </NavLink>
      <NavLink to={routes.connectors} className={() => linkClass(connectorsActive)}>
        {NAV.connectors}
      </NavLink>
      <NavLink to={routes.connection} className={() => linkClass(connectionActive)}>
        {NAV.connection}
      </NavLink>
    </nav>
  )
}
