import { useMemo } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import LogPanel from '../components/LogPanel'
import { Breadcrumbs } from '../components/navigation/Breadcrumbs'
import { buildBreadcrumbs } from '../components/navigation/build-breadcrumbs'
import { ContextBar } from '../components/navigation/ContextBar'
import { AuthUserMenu } from '../components/auth/AuthUserMenu'
import { VendorNav } from '../components/navigation/VendorNav'
import { STUDIO_TITLE } from '../studio/copy'

export const VendorLayout = () => {
  const { pathname } = useLocation()
  const breadcrumbs = useMemo(() => buildBreadcrumbs({ pathname }), [pathname])

  return (
    <div className="min-h-screen bg-slate-50 font-sans">
      <header className="bg-white border-b border-slate-200 sticky top-0 z-20">
        <div className="max-w-[100rem] mx-auto px-4 sm:px-6 py-3 sm:py-4 flex flex-wrap items-center gap-x-3 gap-y-2">
          <div className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 bg-indigo-600">
            <svg className="w-4 h-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
            </svg>
          </div>
          <div className="min-w-0 shrink-0">
            <h1 className="text-base font-semibold text-slate-900 leading-tight whitespace-nowrap">{STUDIO_TITLE}</h1>
            <p className="text-xs text-slate-500 truncate">Vendor administration</p>
          </div>
          <div className="flex min-w-0 basis-full items-center gap-2 lg:basis-auto lg:flex-1">
            <div className="min-w-0 flex-1 overflow-x-auto">
              <VendorNav />
            </div>
            <AuthUserMenu />
          </div>
        </div>
        <ContextBar />
      </header>
      <main className="max-w-6xl mx-auto px-6 py-8 pr-12">
        <Breadcrumbs items={breadcrumbs} />
        <Outlet />
      </main>
      <LogPanel />
    </div>
  )
}
