import { NavLink, Outlet } from 'react-router-dom'
import { NAV } from '../../studio/copy'

const navClass = ({ isActive }) =>
  `block px-3 py-2 rounded-lg text-sm ${
    isActive ? 'bg-indigo-50 text-indigo-800 font-medium' : 'text-slate-700 hover:bg-slate-100'
  }`

export const ProductSettings = () => (
  <div className="max-w-5xl mx-auto w-full">
    <p className="text-xs text-slate-500 mb-4">{NAV.settingsServerScope}</p>
    <div className="flex flex-col sm:flex-row gap-8">
      <aside className="sm:w-48 shrink-0">
        <p className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2 px-3">
          {NAV.settings}
        </p>
        <nav className="space-y-1" aria-label="Settings sections">
          <NavLink to="/settings" end className={navClass}>
            Server config
          </NavLink>
          <NavLink to="/settings/models" className={navClass}>
            Local models
          </NavLink>
          <NavLink to="/settings/audit" className={navClass}>
            Audit log
          </NavLink>
        </nav>
      </aside>
      <main className="flex-1 min-w-0">
        <Outlet />
      </main>
    </div>
  </div>
)
