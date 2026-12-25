import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'

import { ErrorBoundary } from '../components/ErrorBoundary'
import { BootstrapRoute } from '../components/auth/BootstrapRoute'
import SsoCallbackPage from '../pages/SsoCallbackPage'
import SocialCallbackPage from '../pages/SocialCallbackPage'
import SocialLinkPage from '../pages/SocialLinkPage'
import SocialEmailVerifyPage from '../pages/SocialEmailVerifyPage'
import TermsPage from '../pages/TermsPage'
import PrivacyPage from '../pages/PrivacyPage'
import LoginWelcomePage from '../pages/LoginWelcomePage'
import InviteAcceptPage from '../pages/InviteAcceptPage'
import LoginNoAccessPage from '../pages/LoginNoAccessPage'
import LoginPage from '../pages/LoginPage'
import SignUpPage from '../pages/SignUpPage'
import ForgotPasswordPage from '../pages/ForgotPasswordPage'
import OrgLoginPage from '../pages/OrgLoginPage'
import OrgPickerPage from '../pages/OrgPickerPage'
import VendorLoginPage from '../pages/VendorLoginPage'
import NotFoundPage from '../pages/NotFoundPage'
import { getActiveOrgId } from '../lib/active-org-id'

const AuthenticatedRoutes = lazy(() => import('./AuthenticatedRoutes'))
const LoginPortalPage = import.meta.env.DEV
  ? lazy(() => import('../pages/LoginPortalPage'))
  : null

const wrap = (element) => <ErrorBoundary>{element}</ErrorBoundary>

const RootRedirect = () => {
  const cached = getActiveOrgId()
  if (cached) {
    return <Navigate to={`/app/orgs/${encodeURIComponent(cached)}/home`} replace />
  }
  return <Navigate to="/app/home" replace />
}

const AUTH_PREFIXES = [
  '/app',
  '/admin',
  '/change-password',
  '/enroll-mfa',
  '/onboarding',
  '/libraries',
  '/documents',
  '/dashboard',
  '/builder',
  '/organization',
  '/query',
  '/settings',
]

const isAuthenticatedPath = (pathname) =>
  AUTH_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`))

const AuthenticatedArea = () => {
  const { pathname } = useLocation()
  if (!isAuthenticatedPath(pathname)) {
    return wrap(<NotFoundPage />)
  }
  return (
    <Suspense
      fallback={(
        <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
          Loading…
        </div>
      )}
    >
      <AuthenticatedRoutes />
    </Suspense>
  )
}

const loginPage = wrap(<LoginPage />)
const signUpPage = wrap(<SignUpPage />)
const forgotPasswordPage = wrap(<ForgotPasswordPage />)
const loginPortalPage = LoginPortalPage
  ? wrap(
    <BootstrapRoute>
      <Suspense fallback={null}>
        <LoginPortalPage />
      </Suspense>
    </BootstrapRoute>,
  )
  : <Navigate to="/login" replace />
const vendorLoginPage = wrap(<VendorLoginPage />)
const orgLoginPage = wrap(<BootstrapRoute><OrgLoginPage /></BootstrapRoute>)
const orgPickerPage = wrap(<OrgPickerPage />)
const loginNoAccessPage = wrap(<LoginNoAccessPage />)
const loginWelcomePage = wrap(<LoginWelcomePage />)
const socialCallbackPage = wrap(<SocialCallbackPage />)
const socialLinkPage = wrap(<SocialLinkPage />)
const socialEmailVerifyPage = wrap(<SocialEmailVerifyPage />)
const termsPage = wrap(<TermsPage />)
const privacyPage = wrap(<PrivacyPage />)
const rootRedirect = <RootRedirect />
const ssoCallbackPage = wrap(<SsoCallbackPage />)
const inviteAcceptPage = wrap(<InviteAcceptPage />)
const authenticatedArea = <AuthenticatedArea />

export default function ProductApp() {
  return (
    <Routes>
      <Route path="/login" element={loginPage} />
      <Route path="/signup" element={signUpPage} />
      <Route path="/register" element={signUpPage} />
      <Route path="/forgot-password" element={forgotPasswordPage} />
      <Route path="/login/vendor" element={vendorLoginPage} />
      <Route path="/login/portal" element={loginPortalPage} />
      <Route path="/login/org" element={orgLoginPage} />
      <Route path="/login/no-access" element={loginNoAccessPage} />
      <Route path="/login/welcome" element={loginWelcomePage} />
      <Route path="/login/select-org" element={orgPickerPage} />
      <Route path="/login/sso/callback" element={ssoCallbackPage} />
      <Route path="/login/social/callback" element={socialCallbackPage} />
      <Route path="/login/social/link" element={socialLinkPage} />
      <Route path="/login/social/verify-email" element={socialEmailVerifyPage} />
      <Route path="/terms" element={termsPage} />
      <Route path="/privacy" element={privacyPage} />
      <Route path="/invite/accept" element={inviteAcceptPage} />
      <Route path="/" element={rootRedirect} />
      <Route path="*" element={authenticatedArea} />
    </Routes>
  )
}
