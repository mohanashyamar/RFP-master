import { COPY, STEPS } from './copy'

/** Maps wizard steps to product routes (Layer 3 guided flow). */
export const PRODUCT_ONBOARDING_STEPS = STEPS.map((step) => {
  const meta = {
    1: { hint: COPY.step1Hint, productTo: '/builder', productLabel: 'Platform builder' },
    2: { hint: null, productTo: '/builder', productLabel: 'Organization block' },
    3: { hint: COPY.step2Hint, productTo: '/builder', productLabel: 'Platform builder' },
    4: { hint: COPY.step3Hint, productTo: '/libraries', productLabel: 'Libraries' },
    5: { hint: COPY.step4Hint, productTo: '/libraries', productLabel: 'Libraries' },
    6: { hint: COPY.step5Hint, productTo: '/query', productLabel: 'Ask' },
  }[step.id]
  return {
    ...step,
    wizardTo: `/onboarding?step=${step.id}`,
    ...meta,
  }
})
