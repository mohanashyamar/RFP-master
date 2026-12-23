import { NavLink, useLocation } from 'react-router-dom'
import { NAV } from '../../studio/copy'
import { VENDOR_ROUTES } from './nav-routes'
import { useActiveNavScroll } from './useActiveNavScroll'

const linkClass = (active) =>
  `shrink-0 whitespace-nowrap px-3 py-1.5 text-sm rounded-lg ${
    active ? 'bg-indigo-600 text-white' : 'text-slate-600 hover:bg-slate-100'
  }`

export const VendorNav = () => {
  const { pathname } = useLocation()
  const navRef = useActiveNavScroll(pathname)
  return (
    <nav ref={navRef} className="flex flex-nowrap gap-1 overflow-x-auto" aria-label="Vendor admin">
      <NavLink to={VENDOR_ROUTES.home} end className={({ isActive }) => linkClass(isActive || pathname === '/admin')}>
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
