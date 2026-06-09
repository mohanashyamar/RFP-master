import PropTypes from 'prop-types'
import { NavLink, useLocation } from 'react-router-dom'
import { NAV } from '../../studio/copy'
import { buildTenantRoutes, VENDOR_ROUTES } from './nav-routes'
import { useOrg } from '../../context/OrgContext'

const linkClass = (active) =>
  `px-3 py-1.5 text-sm rounded-lg ${
    active ? 'bg-indigo-600 text-white' : 'text-slate-600 hover:bg-slate-100'
  }`

const NavGroup = ({ label, children }) => (
  <div className="flex items-center gap-1">
    <span className="text-[10px] uppercase tracking-wide text-slate-400 font-semibold px-1 hidden lg:inline">
      {label}
    </span>
    {children}
  </div>
)

NavGroup.propTypes = {
  label: PropTypes.string.isRequired,
  children: PropTypes.node,
}

export const AppNav = () => {
  const { pathname } = useLocation()
  const { activeOrgId } = useOrg()
  const routes = buildTenantRoutes(activeOrgId)
  const orgActive = pathname.includes('/organization')
  const librariesActive = pathname.includes('/libraries')
  const settingsActive = pathname.startsWith('/admin/platform')

  return (
    <nav className="flex gap-2 flex-wrap justify-end items-center" aria-label="Main">
      <NavGroup label={NAV.groupPlatform}>
        <NavLink to={VENDOR_ROUTES.home} className={({ isActive }) => linkClass(isActive || pathname === '/admin')}>
          {NAV.home}
        </NavLink>
        <NavLink
          to={routes.organizationStructure}
          className={() => linkClass(orgActive)}
        >
          {NAV.organization}
        </NavLink>
      </NavGroup>
      <span className="text-slate-200 hidden sm:inline" aria-hidden>|</span>
      <NavGroup label={NAV.groupContent}>
        <NavLink
          to={routes.libraries}
          className={() => linkClass(librariesActive)}
        >
          {NAV.libraries}
        </NavLink>
        <NavLink
          to={routes.search}
          className={({ isActive }) => linkClass(isActive || pathname.includes('/query'))}
        >
          {NAV.search}
        </NavLink>
      </NavGroup>
      <span className="text-slate-200 hidden sm:inline" aria-hidden>|</span>
      <NavGroup label={NAV.groupAdmin}>
        <NavLink to={VENDOR_ROUTES.platform} className={() => linkClass(settingsActive)}>
          {NAV.settings}
        </NavLink>
      </NavGroup>
    </nav>
  )
}
