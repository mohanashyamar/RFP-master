import { Navigate, Route, Routes } from 'react-router-dom'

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



export default function ProductApp() {

  return (

    <Routes>

      <Route path="/login" element={wrap(<LoginPortalPage />)} />

      <Route path="/login/vendor" element={wrap(<VendorLoginPage />)} />

      <Route path="/login/org" element={wrap(<OrgLoginPage />)} />

      <Route path="/" element={<RootRedirect />} />



      <Route element={<RequireAuth />}>

        <Route path="/change-password" element={wrap(<ChangePasswordPage />)} />

        <Route element={<VendorLayout />}>

          <Route path="/admin" element={wrap(<Dashboard vendorMode />)} />

          <Route path="/admin/models" element={wrap(<VendorModelCatalog />)} />

          <Route path="/admin/platform" element={wrap(<VendorPlatformSettings />)} />

          <Route path="/admin/audit" element={wrap(<AuditLogPanel />)} />

          <Route path="/onboarding" element={wrap(<OnboardingWizardPage />)} />

        </Route>



        <Route path="/app/orgs/:orgId" element={<TenantOrgRoute />}>

          <Route element={<TenantLayout />}>

            <Route path="home" element={wrap(<TenantHomePage />)} />

            <Route path="connection" element={wrap(<TenantConnectionPage />)} />

            <Route path="organization" element={wrap(<OrganizationLayout />)}>

              <Route index element={<Navigate to="structure" replace />} />

              <Route path="structure" element={<PlatformCanvas view="structure" />} />

              <Route path="infrastructure" element={<PlatformCanvas view="infrastructure" />} />

            </Route>

            <Route path="libraries" element={<LibrariesShell />}>

              <Route index element={<LibrariesList />} />

              <Route path=":projectId" element={<LibraryWorkspace />}>

                <Route index element={<Navigate to="documents" replace />} />

                <Route path="documents" element={<LibraryDocumentsPage />} />

                <Route path="design" element={<LibraryDesignPage />} />

                <Route path="connect" element={<LibraryConnectPage />} />

              </Route>

            </Route>

            <Route path="documents" element={wrap(<TenantDocumentExplorer />)} />

            <Route path="query" element={wrap(<QueryPage />)} />

          </Route>

        </Route>



        <Route path="/app/home" element={<LegacyTenantRedirect target="home" />} />

        <Route path="/app/connection" element={<LegacyTenantRedirect target="connection" />} />

        <Route path="/app/organization" element={<LegacyTenantRedirect target="organization-structure" />} />

        <Route path="/app/organization/structure" element={<LegacyTenantRedirect target="organization-structure" />} />

        <Route path="/app/organization/infrastructure" element={<LegacyTenantRedirect target="organization-infrastructure" />} />

        <Route path="/app/libraries/:projectId/*" element={<LegacyTenantRedirect target="library" />} />

        <Route path="/app/libraries/:projectId" element={<LegacyTenantRedirect target="library" />} />

        <Route path="/app/libraries" element={<LegacyTenantRedirect target="libraries" />} />

        <Route path="/app/documents" element={<LegacyTenantRedirect target="documents" />} />

        <Route path="/app/query" element={<LegacyTenantRedirect target="query" />} />

      </Route>



      <Route path="/libraries/:projectId/*" element={<LegacyTenantRedirect target="library" />} />

      <Route path="/libraries/:projectId" element={<LegacyTenantRedirect target="library" />} />

      <Route path="/libraries" element={<LegacyTenantRedirect target="libraries" />} />

      <Route path="/documents" element={<LegacyTenantRedirect target="documents" />} />

      <Route path="/dashboard" element={<LegacyToAdmin />} />

      <Route path="/builder" element={<LegacyTenantRedirect target="organization-structure" />} />

      <Route path="/builder/*" element={<LegacyTenantRedirect target="organization-structure" />} />

      <Route path="/organization/*" element={<LegacyOrganizationRedirect />} />

      <Route path="/query" element={<LegacyTenantRedirect target="query" />} />

      <Route path="/settings/models" element={<LegacyToAdminModels />} />

      <Route path="/settings" element={<LegacyToAdminPlatform />} />

      <Route path="/settings/*" element={<LegacyToAdminPlatform />} />

    </Routes>

  )

}


