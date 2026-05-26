import { Navigate, Route, Routes } from 'react-router-dom'
import { ErrorBoundary } from '../components/ErrorBoundary'
import { PlatformCanvas } from '../pages/builder/canvas/PlatformCanvas'
import { LibrariesHub } from '../pages/builder/LibrariesHub'
import Dashboard from '../pages/Dashboard'
import QueryPage from '../pages/QueryPage'
import { ProductSettings } from '../pages/product/ProductSettings'
import { ProductSettingsIndex } from '../pages/product/ProductSettingsIndex'
import TemplatesPage from '../pages/TemplatesPage'
import OnboardingWizardPage from '../pages/OnboardingWizardPage'
import { AuditLogPanel } from '../pages/settings/AuditLogPanel'
import { ModelsPanel } from '../pages/settings/ModelsPanel'
import { ProductLayout } from './ProductLayout'

const wrap = (element) => <ErrorBoundary>{element}</ErrorBoundary>

export default function ProductApp() {
  return (
    <Routes>
      <Route element={<ProductLayout />}>
        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={wrap(<Dashboard />)} />
        <Route path="/builder" element={wrap(<PlatformCanvas />)} />
        <Route path="/libraries" element={wrap(<LibrariesHub />)} />
        <Route path="/libraries/:projectId" element={wrap(<LibrariesHub />)} />
        <Route path="/libraries/:projectId/pipeline" element={wrap(<LibrariesHub initialMode="builder" />)} />
        <Route path="/query" element={wrap(<QueryPage />)} />
        <Route path="/onboarding" element={wrap(<OnboardingWizardPage />)} />
        <Route path="/settings" element={wrap(<ProductSettings />)}>
          <Route index element={wrap(<ProductSettingsIndex />)} />
          <Route path="models" element={wrap(<ModelsPanel />)} />
          <Route path="templates" element={wrap(<TemplatesPage />)} />
          <Route path="audit" element={wrap(<AuditLogPanel />)} />
        </Route>
      </Route>
    </Routes>
  )
}
