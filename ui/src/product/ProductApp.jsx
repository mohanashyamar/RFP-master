import { Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom'
import { RequireAuth } from '../components/auth/RequireAuth'
import { ErrorBoundary } from '../components/ErrorBoundary'
import ChangePasswordPage from '../pages/ChangePasswordPage'
import LoginPortalPage from '../pages/LoginPortalPage'
import OrgLoginPage from '../pages/OrgLoginPage'
import VendorLoginPage from '../pages/VendorLoginPage'
import { VendorModelCatalog } from '../pages/admin/VendorModelCatalog'
import { VendorPlatformSettings } from '../pages/admin/VendorPlatformSettings'
import { PlatformCanvas } from '../pages/builder/canvas/PlatformCanvas'
import { LibrariesList } from '../pages/builder/LibrariesList'
import { LibrariesShell } from '../pages/builder/LibrariesShell'
import { LibraryWorkspace } from '../pages/builder/LibraryWorkspace'
import {
  LibraryConnectPage,
  LibraryDesignPage,
  LibraryDocumentsPage,
} from '../pages/builder/library-tab-pages'
import { OrganizationLayout } from '../pages/builder/OrganizationLayout'
import Dashboard from '../pages/Dashboard'
import QueryPage from '../pages/QueryPage'
import OnboardingWizardPage from '../pages/OnboardingWizardPage'
import { TenantDocumentExplorer } from '../pages/tenant/TenantDocumentExplorer'
import { TenantConnectionPage } from '../pages/tenant/TenantConnectionPage'
import { TenantHomePage } from '../pages/tenant/TenantHomePage'
import { AuditLogPanel } from '../pages/settings/AuditLogPanel'
import { TenantLayout } from './TenantLayout'
import { VendorLayout } from './VendorLayout'

const wrap = (element) => <ErrorBoundary>{element}</ErrorBoundary>

const LegacyLibraryRedirect = () => {
  const { projectId } = useParams()
  const { pathname } = useLocation()
  if (!projectId) return <Navigate to="/app/libraries" replace />
  if (pathname.includes('/pipeline')) {
    return <Navigate to={`/app/libraries/${encodeURIComponent(projectId)}/design`} replace />
  }
  return <Navigate to={`/app/libraries/${encodeURIComponent(projectId)}/documents`} replace />
}

const LegacyToAdmin = () => <Navigate to="/admin" replace />
const LegacyToAppOrg = () => <Navigate to="/app/organization/structure" replace />

const LegacyOrganizationRedirect = () => {
  const { pathname } = useLocation()
  if (pathname.includes('/infrastructure')) {
    return <Navigate to="/app/organization/infrastructure" replace />
  }
  return <Navigate to="/app/organization/structure" replace />
}
const LegacyToAppLibraries = () => <Navigate to="/app/libraries" replace />
const LegacyToAppDocuments = () => <Navigate to="/app/documents" replace />
const LegacyToAppQuery = () => <Navigate to="/app/query" replace />
const LegacyToAdminPlatform = () => <Navigate to="/admin/platform" replace />
const LegacyToAdminModels = () => <Navigate to="/admin/models" replace />

export default function ProductApp() {
  return (
    <Routes>
      <Route path="/login" element={wrap(<LoginPortalPage />)} />
      <Route path="/login/vendor" element={wrap(<VendorLoginPage />)} />
      <Route path="/login/org" element={wrap(<OrgLoginPage />)} />
      <Route path="/" element={<Navigate to="/app/home" replace />} />

      <Route element={<RequireAuth />}>
        <Route path="/change-password" element={wrap(<ChangePasswordPage />)} />
        <Route element={<VendorLayout />}>
          <Route path="/admin" element={wrap(<Dashboard vendorMode />)} />
          <Route path="/admin/models" element={wrap(<VendorModelCatalog />)} />
          <Route path="/admin/platform" element={wrap(<VendorPlatformSettings />)} />
          <Route path="/admin/audit" element={wrap(<AuditLogPanel />)} />
          <Route path="/onboarding" element={wrap(<OnboardingWizardPage />)} />
        </Route>

        <Route element={<TenantLayout />}>
        <Route path="/app/home" element={wrap(<TenantHomePage />)} />
        <Route path="/app/connection" element={wrap(<TenantConnectionPage />)} />
        <Route path="/app/organization" element={wrap(<OrganizationLayout />)}>
          <Route index element={<Navigate to="structure" replace />} />
          <Route path="structure" element={<PlatformCanvas view="structure" />} />
          <Route path="infrastructure" element={<PlatformCanvas view="infrastructure" />} />
        </Route>
        <Route path="/app/libraries" element={wrap(<LibrariesShell />)}>
          <Route index element={<LibrariesList />} />
          <Route path=":projectId" element={<LibraryWorkspace />}>
            <Route index element={<Navigate to="documents" replace />} />
            <Route path="documents" element={<LibraryDocumentsPage />} />
            <Route path="design" element={<LibraryDesignPage />} />
            <Route path="connect" element={<LibraryConnectPage />} />
          </Route>
        </Route>
        <Route path="/app/documents" element={wrap(<TenantDocumentExplorer />)} />
        <Route path="/app/query" element={wrap(<QueryPage />)} />
        </Route>
      </Route>

      <Route path="/libraries/:projectId/*" element={<LegacyLibraryRedirect />} />
      <Route path="/libraries/:projectId" element={<LegacyLibraryRedirect />} />
      <Route path="/libraries" element={<LegacyToAppLibraries />} />
      <Route path="/documents" element={<LegacyToAppDocuments />} />
      <Route path="/dashboard" element={<LegacyToAdmin />} />
      <Route path="/builder" element={<LegacyToAppOrg />} />
      <Route path="/builder/*" element={<LegacyToAppOrg />} />
      <Route path="/organization/*" element={<LegacyOrganizationRedirect />} />
      <Route path="/query" element={<LegacyToAppQuery />} />
      <Route path="/settings" element={<LegacyToAdminPlatform />} />
      <Route path="/settings/*" element={<LegacyToAdminPlatform />} />
      <Route path="/settings/models" element={<LegacyToAdminModels />} />
    </Routes>
  )
}
