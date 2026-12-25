import PropTypes from 'prop-types'
import { useEffect, useId, useRef, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { AuthUserMenu } from '../components/auth/AuthUserMenu'
import { EmailVerificationBanner } from '../components/auth/EmailVerificationBanner'
import { ContextBar } from '../components/navigation/ContextBar'
import { STUDIO_TITLE } from '../studio/copy'

export const AppShell = ({ subtitle, sidebar, mainClass, banner }) => {
  const { pathname } = useLocation()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const menuButtonRef = useRef(null)
  const closeButtonRef = useRef(null)
  const drawerTitleId = useId()

  useEffect(() => {
    setDrawerOpen(false)
  }, [pathname])

  useEffect(() => {
    if (!drawerOpen) return undefined
    closeButtonRef.current?.focus()
    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        setDrawerOpen(false)
        menuButtonRef.current?.focus()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [drawerOpen])

  const closeDrawer = () => {
    setDrawerOpen(false)
    menuButtonRef.current?.focus()
  }

  return (
    <div className="min-h-screen bg-slate-50 font-sans lg:flex">
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col">
        <div className="border-b border-slate-200 px-4 py-4">
          <p className="text-base font-semibold text-slate-900">{STUDIO_TITLE}</p>
          <p className="truncate text-xs text-slate-500">{subtitle}</p>
        </div>
        <div className="flex-1 overflow-y-auto px-3 py-3">{sidebar}</div>
        <div className="border-t border-slate-200 px-3 py-3">
          <AuthUserMenu />
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 border-b border-slate-200 bg-white lg:hidden">
          <div className="flex items-center gap-3 px-4 py-3">
            <button
              ref={menuButtonRef}
              type="button"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-slate-800"
              aria-expanded={drawerOpen}
              aria-controls="mobile-nav-drawer"
              onClick={() => setDrawerOpen(true)}
            >
              Menu
            </button>
            <div className="min-w-0 flex-1">
              <p className="whitespace-nowrap text-sm font-semibold text-slate-900">{STUDIO_TITLE}</p>
              <p className="truncate text-xs text-slate-500">{subtitle}</p>
            </div>
            <AuthUserMenu />
          </div>
        </header>

        {drawerOpen ? (
          <div className="fixed inset-0 z-40 lg:hidden">
            <button
              type="button"
              className="absolute inset-0 bg-slate-900/40"
              aria-label="Close menu"
              onClick={closeDrawer}
            />
            <div
              id="mobile-nav-drawer"
              role="dialog"
              aria-modal="true"
              aria-labelledby={drawerTitleId}
              className="relative flex h-full w-72 max-w-[85vw] flex-col bg-white shadow-xl"
            >
              <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                <p id={drawerTitleId} className="text-sm font-semibold text-slate-900">
                  Menu
                </p>
                <button
                  ref={closeButtonRef}
                  type="button"
                  className="rounded-lg px-2 py-1 text-sm text-slate-700 hover:bg-slate-100"
                  onClick={closeDrawer}
                >
                  Close
                </button>
              </div>
              <div className="flex-1 overflow-y-auto px-3 py-3">{sidebar}</div>
            </div>
          </div>
        ) : null}

        <ContextBar />
        <EmailVerificationBanner />
        {banner}
        <main id="main-content" className={mainClass}>
          <Outlet />
        </main>
      </div>
    </div>
  )
}

AppShell.propTypes = {
  subtitle: PropTypes.string,
  sidebar: PropTypes.node.isRequired,
  mainClass: PropTypes.string.isRequired,
  banner: PropTypes.node,
}
