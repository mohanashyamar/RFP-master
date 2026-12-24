import { Link, useSearchParams } from 'react-router-dom'
import { PageHeader } from '../components/PageHeader'
import { buildTenantRoutes } from '../components/navigation/nav-routes'
import { useOrg } from '../context/OrgContext'
import RagStudio from './studio/RagStudio'

export default function OnboardingWizardPage() {
  const [params, setParams] = useSearchParams()
  const { activeOrgId } = useOrg()
  const routes = buildTenantRoutes(activeOrgId)
  const raw = Number(params.get('step'))
  const initialStep = raw >= 1 && raw <= 6 ? raw : 1

  return (
    <div className="space-y-4">
      <PageHeader
        title="Guided setup"
        description="Step-by-step wizard from organization name through your first question."
        actions={(
          <Link
            to={routes.libraries}
            className="text-sm font-medium text-indigo-700 hover:text-indigo-800"
          >
            Exit to app →
          </Link>
        )}
      />
      <RagStudio
        initialStep={initialStep}
        onStepChange={(next) => {
          if (String(next) !== params.get('step')) {
            setParams({ step: String(next) }, { replace: true })
          }
        }}
      />
    </div>
  )
}
