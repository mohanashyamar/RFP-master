import { NavLink, Outlet } from 'react-router-dom'
import LogPanel from '../components/LogPanel'
import { ProductOnboarding } from '../components/ProductOnboarding'
import { useOrg } from '../context/OrgContext'
import { useHealth } from '../hooks/useApiQuery'
import { STUDIO_SUBTITLE, STUDIO_TITLE } from '../studio/copy'

const navClass = ({ isActive }) =>
  `px-3 py-1.5 text-sm rounded-lg ${
    isActive ? 'bg-indigo-600 text-white' : 'text-slate-600 hover:bg-slate-100'
  }`

export const ProductLayout = () => {
  const { data: health } = useHealth()
  const { organizations, activeOrgId, setActiveOrgId, isLoading: orgsLoading } = useOrg()
  const showKbWarning = health && health.db_ready === false
  const activeOrg = organizations.find((o) => o.id === activeOrgId)

  return (
    <div className="min-h-screen bg-slate-50 font-sans">
      <header className="bg-white border-b border-slate-200 sticky top-0 z-20">
        <div className="max-w-6xl mx-auto px-6 py-4 flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 bg-indigo-600">
            <svg className="w-4 h-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
            </svg>
          </div>
          <div className="flex-1">
            <h1 className="text-base font-semibold text-slate-900 leading-tight">{STUDIO_TITLE}</h1>
            <p className="text-xs text-slate-500">{STUDIO_SUBTITLE}</p>
          </div>
          {organizations.length > 0 && (
            <label className="flex items-center gap-2 text-sm text-slate-600">
              <span className="sr-only">Active organization</span>
              <select
                value={activeOrgId || ''}
                disabled={orgsLoading}
                onChange={(e) => setActiveOrgId(e.target.value)}
                className="border border-slate-200 rounded-md px-2 py-1 bg-white max-w-[12rem]"
                aria-label="Active organization"
              >
                {organizations.map((org) => (
                  <option key={org.id} value={org.id}>
                    {org.display_name || org.id}
                  </option>
                ))}
              </select>
            </label>
          )}
          {activeOrg && (
            <span className="text-xs text-slate-500 hidden sm:inline" title={activeOrg.id}>
              {activeOrg.running ? 'Running' : 'Stopped'}
            </span>
          )}
          <nav className="flex gap-1 flex-wrap justify-end" aria-label="Main">
            <NavLink to="/dashboard" className={navClass}>
              Dashboard
            </NavLink>
            <NavLink to="/builder" className={navClass}>
              Platform builder
            </NavLink>
            <NavLink to="/libraries" className={navClass}>
              Libraries
            </NavLink>
            <NavLink to="/query" className={navClass}>
              Ask
            </NavLink>
            <NavLink to="/settings" className={navClass}>
              Settings
            </NavLink>
          </nav>
        </div>
        {showKbWarning && (
          <div className="bg-amber-50 border-t border-amber-200 px-6 py-2 text-sm text-amber-900" role="status">
            Knowledge base is not indexed. Open <strong>Libraries</strong> to upload and index documents.
          </div>
        )}
      </header>
      <main className="max-w-6xl mx-auto px-6 py-8">
        <ProductOnboarding />
        <Outlet />
      </main>
      <LogPanel />
    </div>
  )
}
