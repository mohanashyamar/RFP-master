import { useMemo } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import LogPanel from '../components/LogPanel'
import { Breadcrumbs } from '../components/navigation/Breadcrumbs'
import { buildBreadcrumbs } from '../components/navigation/build-breadcrumbs'
import { ContextBar } from '../components/navigation/ContextBar'
import { AuthUserMenu } from '../components/auth/AuthUserMenu'
import { TenantNav } from '../components/navigation/TenantNav'
import { TenantSupportBanner } from '../components/navigation/TenantSupportBanner'
import { isWideLayoutPath, parseLibraryProjectId } from '../components/navigation/nav-routes'
import { useOrg } from '../context/OrgContext'
import { useLibrary } from '../context/LibraryContext'
import { useWorkspaceStructure } from '../hooks/useApiQuery'
import { STUDIO_TITLE } from '../studio/copy'

export const TenantLayout = () => {
  const { pathname } = useLocation()
  const { organizations, activeOrgId } = useOrg()
  const { activeProjectDisplayName } = useLibrary()
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const activeOrg = organizations.find((o) => o.id === activeOrgId)
  const wide = isWideLayoutPath(pathname)
  const isStructureCanvas = pathname.includes('/organization/structure')
  const routeProjectId = parseLibraryProjectId(pathname)
  const libraries = (structureData?.structure?.nodes || []).filter((n) => n.project_id)
  const libNode = libraries.find((l) => l.project_id === routeProjectId)
  const libraryName = activeProjectDisplayName || libNode?.display_name

  const breadcrumbs = useMemo(
    () =>
      buildBreadcrumbs({
        pathname,
        orgName: activeOrg?.display_name,
        libraryName,
      }),
    [pathname, activeOrg?.display_name, libraryName],
  )

  const mainClass = (() => {
    if (!wide) return 'max-w-6xl mx-auto px-4 sm:px-6 py-6 sm:py-8 pr-12'
    if (isStructureCanvas) {
      return 'flex-1 min-h-0 overflow-hidden w-full max-w-none px-4 sm:px-6 pt-2 flex flex-col'
    }
    return 'w-full max-w-none px-4 sm:px-6 py-6'
  })()

  return (
    <div className={`${isStructureCanvas ? 'h-screen flex flex-col' : 'min-h-screen'} bg-slate-50 font-sans`}>
      <header className="bg-white border-b border-slate-200 sticky top-0 z-20">
        <div className="max-w-[100rem] mx-auto px-4 sm:px-6 py-3 sm:py-4 flex flex-wrap items-center gap-x-3 gap-y-2">
          <div className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 bg-indigo-600">
            <svg className="w-4 h-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
            </svg>
          </div>
          <div className="min-w-0 shrink-0">
            <h1 className="text-base font-semibold text-slate-900 leading-tight whitespace-nowrap">{STUDIO_TITLE}</h1>
            <p className="text-xs text-slate-500 truncate max-w-[10rem] sm:max-w-none">
              {activeOrg ? activeOrg.display_name : 'Organization workspace'}
            </p>
          </div>
          <div className="flex min-w-0 basis-full items-center gap-2 lg:basis-auto lg:flex-1">
            <div className="min-w-0 flex-1 overflow-x-auto">
              <TenantNav />
            </div>
            <AuthUserMenu />
          </div>
        </div>
        <ContextBar />
      </header>
      <main className={mainClass}>
        {!isStructureCanvas && <Breadcrumbs items={breadcrumbs} />}
        <TenantSupportBanner />
        <Outlet />
      </main>
      <LogPanel />
    </div>
  )
}
