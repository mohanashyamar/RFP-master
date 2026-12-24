import PropTypes from 'prop-types'
import { Navigate, Route, Routes, useParams } from 'react-router-dom'

import { RequireAuth } from '../components/auth/RequireAuth'
import { RequireOrgAdmin } from '../components/auth/RequireOrgAdmin'
import { RequireVendor } from '../components/auth/RequireVendor'
import { ErrorBoundary } from '../components/ErrorBoundary'
import { BootstrapRoute } from '../components/auth/BootstrapRoute'
import ChangePasswordPage from '../pages/ChangePasswordPage'
import MfaEnrollmentPage from '../pages/MfaEnrollmentPage'
import SsoCallbackPage from '../pages/SsoCallbackPage'
import SocialCallbackPage from '../pages/SocialCallbackPage'
import LoginWelcomePage from '../pages/LoginWelcomePage'
import InviteAcceptPage from '../pages/InviteAcceptPage'
import LoginNoAccessPage from '../pages/LoginNoAccessPage'
import LoginPage from '../pages/LoginPage'
import LoginPortalPage from '../pages/LoginPortalPage'
import OrgLoginPage from '../pages/OrgLoginPage'
import OrgPickerPage from '../pages/OrgPickerPage'
import VendorLoginPage from '../pages/VendorLoginPage'
import { VendorModelCatalog } from '../pages/admin/VendorModelCatalog'
import { VendorVectorDbPanel } from '../pages/admin/VendorVectorDbPanel'
import { VendorPlatformSettings } from '../pages/admin/VendorPlatformSettings'
import { VendorLogsPage } from '../pages/admin/VendorLogsPage'
import {
  TenantAdminAuditPage,
  TenantAdminIngestPage,
  TenantAdminMembersPage,
  TenantAdminModelsPage,
  TenantAdminSecurityPage,
} from '../pages/tenant/admin/TenantAdminPages'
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
import { LegacyTenantRedirect } from './LegacyTenantRedirect'
import { TenantLayout } from './TenantLayout'
import { TenantOrgRoute } from './TenantOrgRoute'
import { VendorLayout } from './VendorLayout'
import { getActiveOrgId } from '../lib/active-org-id'

const wrap = (element) => <ErrorBoundary>{element}</ErrorBoundary>

const RootRedirect = () => {
  const cached = getActiveOrgId()
  if (cached) {
    return <Navigate to={`/app/orgs/${encodeURIComponent(cached)}/home`} replace />
  }
  return <Navigate to="/app/home" replace />
}

const LegacyToAdmin = () => <Navigate to="/admin" replace />
const LegacyToAdminPlatform = () => <Navigate to="/admin/platform" replace />
const LegacyToAdminModels = () => <Navigate to="/admin/models" replace />

const LegacyOrganizationRedirect = () => (
  <LegacyTenantRedirect target="organization-structure" />
)

const loginPage = wrap(<LoginPage />)
const loginPortalPage = wrap(<BootstrapRoute><LoginPortalPage /></BootstrapRoute>)
const vendorLoginPage = wrap(<VendorLoginPage />)
const orgLoginPage = wrap(<BootstrapRoute><OrgLoginPage /></BootstrapRoute>)
const orgPickerPage = wrap(<OrgPickerPage />)
const loginNoAccessPage = wrap(<LoginNoAccessPage />)
const loginWelcomePage = wrap(<LoginWelcomePage />)
const socialCallbackPage = wrap(<SocialCallbackPage />)
const rootRedirect = <RootRedirect />
const changePasswordPage = wrap(<ChangePasswordPage />)
const mfaEnrollmentPage = wrap(<MfaEnrollmentPage />)
const ssoCallbackPage = wrap(<SsoCallbackPage />)
const inviteAcceptPage = wrap(<InviteAcceptPage />)
const onboardingPage = wrap(<OnboardingWizardPage />)
const requireAuth = <RequireAuth />
const requireVendor = <RequireVendor />
const vendorLayout = <VendorLayout />
const adminDashboard = wrap(<Dashboard vendorMode />)
const vendorModelCatalog = wrap(<VendorModelCatalog />)
const vendorVectorDbPanel = wrap(<VendorVectorDbPanel />)
const vendorPlatformSettings = wrap(<VendorPlatformSettings />)
const vendorLogsPage = wrap(<VendorLogsPage />)
const auditLogPanel = wrap(<AuditLogPanel />)
const tenantAdminMembersPage = wrap(<TenantAdminMembersPage />)
const tenantAdminSecurityPage = wrap(<TenantAdminSecurityPage />)
const tenantAdminModelsPage = wrap(<TenantAdminModelsPage />)
const tenantAdminIngestPage = wrap(<TenantAdminIngestPage />)
const tenantAdminAuditPage = wrap(<TenantAdminAuditPage />)
const requireOrgMembers = <RequireOrgAdmin permission="members" />
const requireOrgSettings = <RequireOrgAdmin permission="settings" />
const requireOrgIngest = <RequireOrgAdmin permission="ingest" />
const requireOrgStructure = <RequireOrgAdmin permission="structure" />
const OrgPathRedirect = ({ suffix }) => {
  const { orgId } = useParams()
  return <Navigate to={`/app/orgs/${encodeURIComponent(orgId)}/${suffix}`} replace />
}
OrgPathRedirect.propTypes = { suffix: PropTypes.string.isRequired }
const redirectToConnect = <OrgPathRedirect suffix="connect" />
const redirectToAsk = <OrgPathRedirect suffix="query" />
const tenantOrgRoute = <TenantOrgRoute />
const tenantLayout = <TenantLayout />
const tenantHomePage = wrap(<TenantHomePage />)
const tenantConnectionPage = wrap(<TenantConnectionPage />)
const organizationLayout = wrap(<OrganizationLayout />)
const navigateToStructure = <Navigate to="structure" replace />
const structureCanvas = <PlatformCanvas view="structure" />
const infrastructureCanvas = <PlatformCanvas view="infrastructure" />
const librariesShell = <LibrariesShell />
const librariesList = <LibrariesList />
const libraryWorkspace = <LibraryWorkspace />
const navigateToDocuments = <Navigate to="documents" replace />
const libraryDocumentsPage = <LibraryDocumentsPage />
const libraryDesignPage = <LibraryDesignPage />
const libraryConnectPage = <LibraryConnectPage />
const tenantDocumentExplorer = wrap(<TenantDocumentExplorer />)
const queryPage = wrap(<QueryPage />)
const legacyHome = <LegacyTenantRedirect target="home" />
const legacyConnection = <LegacyTenantRedirect target="connection" />
const legacyOrganization = <LegacyTenantRedirect target="organization-structure" />
const legacyOrganizationStructure = <LegacyTenantRedirect target="organization-structure" />
const legacyOrganizationInfrastructure = (
  <LegacyTenantRedirect target="organization-infrastructure" />
)
const legacyLibrary = <LegacyTenantRedirect target="library" />
const legacyLibraries = <LegacyTenantRedirect target="libraries" />
const legacyDocuments = <LegacyTenantRedirect target="documents" />
const legacyQuery = <LegacyTenantRedirect target="query" />
const legacyToAdmin = <LegacyToAdmin />
const legacyOrganizationRedirect = <LegacyOrganizationRedirect />
const legacyToAdminModels = <LegacyToAdminModels />
const legacyToAdminPlatform = <LegacyToAdminPlatform />

export default function ProductApp() {
  return (
    <Routes>
      <Route path="/login" element={loginPage} />
      <Route path="/login/vendor" element={vendorLoginPage} />
      <Route path="/login/portal" element={loginPortalPage} />
      <Route path="/login/org" element={orgLoginPage} />
      <Route path="/login/no-access" element={loginNoAccessPage} />
      <Route path="/login/welcome" element={loginWelcomePage} />
      <Route path="/login/select-org" element={orgPickerPage} />
      <Route path="/login/sso/callback" element={ssoCallbackPage} />
      <Route path="/login/social/callback" element={socialCallbackPage} />
      <Route path="/invite/accept" element={inviteAcceptPage} />
      <Route path="/" element={rootRedirect} />

      <Route element={requireAuth}>
        <Route path="/change-password" element={changePasswordPage} />
        <Route path="/enroll-mfa" element={mfaEnrollmentPage} />
        <Route element={requireOrgStructure}>
          <Route element={tenantLayout}>
            <Route path="/onboarding" element={onboardingPage} />
          </Route>
        </Route>
        <Route element={requireVendor}>
          <Route element={vendorLayout}>
            <Route path="/admin" element={adminDashboard} />
            <Route path="/admin/models" element={vendorModelCatalog} />
            <Route path="/admin/vector-db" element={vendorVectorDbPanel} />
            <Route path="/admin/platform" element={vendorPlatformSettings} />
            <Route path="/admin/audit" element={auditLogPanel} />
            <Route path="/admin/logs" element={vendorLogsPage} />
          </Route>
        </Route>

        <Route path="/app/orgs/:orgId" element={tenantOrgRoute}>
          <Route element={tenantLayout}>
            <Route path="home" element={tenantHomePage} />
            <Route path="connect" element={tenantConnectionPage} />
            <Route path="connection" element={redirectToConnect} />
            <Route path="ask" element={redirectToAsk} />
            <Route element={requireOrgMembers}>
              <Route path="admin/members" element={tenantAdminMembersPage} />
            </Route>
            <Route element={requireOrgSettings}>
              <Route path="admin/security" element={tenantAdminSecurityPage} />
              <Route path="admin/models" element={tenantAdminModelsPage} />
              <Route path="admin/audit" element={tenantAdminAuditPage} />
            </Route>
            <Route element={requireOrgIngest}>
              <Route path="admin/ingest" element={tenantAdminIngestPage} />
            </Route>
            <Route path="organization" element={organizationLayout}>
              <Route index element={navigateToStructure} />
              <Route path="structure" element={structureCanvas} />
              <Route path="infrastructure" element={infrastructureCanvas} />
            </Route>
            <Route path="libraries" element={librariesShell}>
              <Route index element={librariesList} />
              <Route path=":projectId" element={libraryWorkspace}>
                <Route index element={navigateToDocuments} />
                <Route path="documents" element={libraryDocumentsPage} />
                <Route path="design" element={libraryDesignPage} />
                <Route path="connect" element={libraryConnectPage} />
              </Route>
            </Route>
            <Route path="documents" element={tenantDocumentExplorer} />
            <Route path="query" element={queryPage} />
          </Route>
        </Route>

        <Route path="/app/home" element={legacyHome} />
        <Route path="/app/connection" element={legacyConnection} />
        <Route path="/app/connect" element={legacyConnection} />
        <Route path="/app/ask" element={legacyQuery} />
        <Route path="/app/organization" element={legacyOrganization} />
        <Route path="/app/organization/structure" element={legacyOrganizationStructure} />
        <Route path="/app/organization/infrastructure" element={legacyOrganizationInfrastructure} />
        <Route path="/app/libraries/:projectId/*" element={legacyLibrary} />
        <Route path="/app/libraries/:projectId" element={legacyLibrary} />
        <Route path="/app/libraries" element={legacyLibraries} />
        <Route path="/app/documents" element={legacyDocuments} />
        <Route path="/app/query" element={legacyQuery} />
      </Route>

      <Route element={requireAuth}>
        <Route path="/libraries/:projectId/*" element={legacyLibrary} />
        <Route path="/libraries/:projectId" element={legacyLibrary} />
        <Route path="/libraries" element={legacyLibraries} />
        <Route path="/documents" element={legacyDocuments} />
        <Route path="/dashboard" element={legacyToAdmin} />
        <Route path="/builder" element={legacyOrganizationStructure} />
        <Route path="/builder/*" element={legacyOrganizationStructure} />
        <Route path="/organization/*" element={legacyOrganizationRedirect} />
        <Route path="/query" element={legacyQuery} />
        <Route path="/settings/models" element={legacyToAdminModels} />
        <Route path="/settings" element={legacyToAdminPlatform} />
        <Route path="/settings/*" element={legacyToAdminPlatform} />
      </Route>
    </Routes>
  )
}
