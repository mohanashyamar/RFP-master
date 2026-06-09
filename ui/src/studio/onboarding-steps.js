import { COPY, STEPS } from './copy'
import { buildTenantRoutes } from '../components/navigation/nav-routes'

/** Maps wizard steps to product routes (Layer 3 guided flow). */
export const buildProductOnboardingSteps = (orgId) => {
  const routes = buildTenantRoutes(orgId)
  return STEPS.map((step) => {
    const meta = {
      1: { hint: COPY.step1Hint, productTo: routes.organizationStructure, productLabel: 'Organization' },
      2: { hint: null, productTo: routes.organizationStructure, productLabel: 'Organization' },
      3: { hint: COPY.step2Hint, productTo: routes.organizationInfrastructure, productLabel: 'Infrastructure' },
      4: { hint: COPY.step3Hint, productTo: routes.libraries, productLabel: 'Libraries' },
      5: { hint: COPY.step4Hint, productTo: routes.libraries, productLabel: 'Libraries' },
      6: { hint: COPY.step5Hint, productTo: routes.search, productLabel: 'Search' },
    }[step.id]
    return {
      ...step,
      wizardTo: `/onboarding?step=${step.id}`,
      ...meta,
    }
  })
}

/** @deprecated Use buildProductOnboardingSteps(orgId) */
export const PRODUCT_ONBOARDING_STEPS = buildProductOnboardingSteps('')
