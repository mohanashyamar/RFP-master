const storageKey = (userId) => `rag-studio:onboarding:${userId || 'anonymous'}`

const emptyProgress = () => ({
  documents: false,
  ask: false,
  citation: false,
  dismissed: false,
  tourDismissed: false,
})

export const readOnboardingProgress = (userId) => {
  try {
    const raw = globalThis.localStorage?.getItem(storageKey(userId))
    if (!raw) return emptyProgress()
    const parsed = JSON.parse(raw)
    return { ...emptyProgress(), ...parsed }
  } catch {
    return emptyProgress()
  }
}

export const writeOnboardingProgress = (userId, patch) => {
  const next = { ...readOnboardingProgress(userId), ...patch }
  globalThis.localStorage?.setItem(storageKey(userId), JSON.stringify(next))
  return next
}

export const markOnboardingStep = (userId, step) => {
  if (!userId || !step) return readOnboardingProgress(userId)
  return writeOnboardingProgress(userId, { [step]: true })
}

export const onboardingCompletedCount = (progress) =>
  ['documents', 'ask', 'citation'].filter((step) => progress?.[step]).length
