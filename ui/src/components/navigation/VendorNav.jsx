import { NavLink, useLocation } from 'react-router-dom'
import { NAV } from '../../studio/copy'
import { VENDOR_ROUTES } from './nav-routes'

const linkClass = (active) =>
  `px-3 py-1.5 text-sm rounded-lg ${
    active ? 'bg-indigo-600 text-white' : 'text-slate-600 hover:bg-slate-100'
  }`

export const VendorNav = () => {
  const { pathname } = useLocation()
  return (
    <nav className="flex gap-1 flex-wrap justify-end" aria-label="Vendor admin">
      <NavLink to={VENDOR_ROUTES.home} className={({ isActive }) => linkClass(isActive || pathname === '/admin')}>
        {NAV.vendorHome}
      </NavLink>
      <NavLink to={VENDOR_ROUTES.models} className={({ isActive }) => linkClass(isActive)}>
        {NAV.modelCatalog}
      </NavLink>
      <NavLink to={VENDOR_ROUTES.vectorDb} className={({ isActive }) => linkClass(isActive)}>
        {NAV.vectorDbCatalog}
      </NavLink>
      <NavLink to={VENDOR_ROUTES.platform} className={({ isActive }) => linkClass(isActive)}>
        {NAV.platformSettings}
      </NavLink>
      <NavLink to={VENDOR_ROUTES.audit} className={({ isActive }) => linkClass(isActive)}>
        {NAV.auditLog}
      </NavLink>
    </nav>
  )
}
