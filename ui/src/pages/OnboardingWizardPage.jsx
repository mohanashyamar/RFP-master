import { Link, useSearchParams } from 'react-router-dom'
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
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Guided setup</h2>
          <p className="text-sm text-slate-600 mt-0.5">
            Step-by-step wizard from organization name through your first search.
          </p>
        </div>
        <Link
          to={routes.libraries}
          className="text-sm text-indigo-600 hover:text-indigo-800 font-medium"
        >
          Exit to app →
        </Link>
      </div>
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
