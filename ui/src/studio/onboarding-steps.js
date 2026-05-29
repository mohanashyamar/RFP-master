import { COPY, STEPS } from './copy'

/** Maps wizard steps to product routes (Layer 3 guided flow). */
export const PRODUCT_ONBOARDING_STEPS = STEPS.map((step) => {
  const meta = {
    1: { hint: COPY.step1Hint, productTo: '/app/organization/structure', productLabel: 'Organization' },
    2: { hint: null, productTo: '/app/organization/structure', productLabel: 'Organization' },
    3: { hint: COPY.step2Hint, productTo: '/app/organization/infrastructure', productLabel: 'Infrastructure' },
    4: { hint: COPY.step3Hint, productTo: '/app/libraries', productLabel: 'Libraries' },
    5: { hint: COPY.step4Hint, productTo: '/app/libraries', productLabel: 'Libraries' },
    6: { hint: COPY.step5Hint, productTo: '/app/query', productLabel: 'Search' },
  }[step.id]
  return {
    ...step,
    wizardTo: `/onboarding?step=${step.id}`,
    ...meta,
  }
})
