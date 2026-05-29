import PropTypes from 'prop-types'
import { NavLink, useLocation } from 'react-router-dom'
import { NAV } from '../../studio/copy'
import { TENANT_ROUTES, VENDOR_ROUTES } from './nav-routes'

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
  const orgActive =
    pathname.startsWith('/organization')
    || pathname.startsWith('/builder')
    || pathname.startsWith('/app/organization')
  const librariesActive =
    pathname.startsWith('/libraries')
    || pathname.startsWith('/app/libraries')
  const settingsActive =
    pathname.startsWith('/settings')
    || pathname.startsWith('/admin/platform')

  return (
    <nav className="flex gap-2 flex-wrap justify-end items-center" aria-label="Main">
      <NavGroup label={NAV.groupPlatform}>
        <NavLink to={VENDOR_ROUTES.home} className={({ isActive }) => linkClass(isActive || pathname === '/admin')}>
          {NAV.home}
        </NavLink>
        <NavLink
          to={TENANT_ROUTES.organizationStructure}
          className={() => linkClass(orgActive)}
        >
          {NAV.organization}
        </NavLink>
      </NavGroup>
      <span className="text-slate-200 hidden sm:inline" aria-hidden>|</span>
      <NavGroup label={NAV.groupContent}>
        <NavLink
          to={TENANT_ROUTES.libraries}
          className={() => linkClass(librariesActive)}
        >
          {NAV.libraries}
        </NavLink>
        <NavLink
          to={TENANT_ROUTES.search}
          className={({ isActive }) => linkClass(isActive || pathname.startsWith('/app/query') || pathname.startsWith('/query'))}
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
