const TRIAL_ACTIVE_KEY = 'rag-studio:trial-active'
const SESSION_END_KEY = 'rag-studio:session-end-reason'

export const markTrialSession = () => {
  if (globalThis.sessionStorage === undefined) return
  globalThis.sessionStorage.setItem(TRIAL_ACTIVE_KEY, '1')
}

export const clearTrialSession = () => {
  if (globalThis.sessionStorage === undefined) return
  globalThis.sessionStorage.removeItem(TRIAL_ACTIVE_KEY)
}

export const isTrialSessionMarked = () => {
  if (globalThis.sessionStorage === undefined) return false
  return globalThis.sessionStorage.getItem(TRIAL_ACTIVE_KEY) === '1'
}

export const rememberSessionEnd = (reason) => {
  if (globalThis.sessionStorage === undefined) return
  if (reason) globalThis.sessionStorage.setItem(SESSION_END_KEY, reason)
}

export const consumeSessionEndReason = () => {
  if (globalThis.sessionStorage === undefined) return ''
  const reason = globalThis.sessionStorage.getItem(SESSION_END_KEY) || ''
  globalThis.sessionStorage.removeItem(SESSION_END_KEY)
  return reason
}

export const trialExpiredLoginPath = () => {
  if (isTrialSessionMarked()) {
    rememberSessionEnd('trial_expired')
    clearTrialSession()
    return '/login?reason=trial_expired'
  }
  return '/login'
}
