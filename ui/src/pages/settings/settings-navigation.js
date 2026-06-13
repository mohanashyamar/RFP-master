/** Navigate to Settings tab and optionally expand sections. */

export const SETTINGS_NAV_EVENT = 'rag-studio-open-settings'

let pendingSwitchToLocal = false

export function consumePendingSwitchToLocal() {
  const value = pendingSwitchToLocal
  pendingSwitchToLocal = false
  return value
}

export function openSettingsRetrieval() {
  globalThis.dispatchEvent(new CustomEvent(SETTINGS_NAV_EVENT, {
    detail: { expandRetrieval: true },
  }))
}

export function openSettingsInferenceStack({ switchToLocal = false } = {}) {
  if (switchToLocal) pendingSwitchToLocal = true
  globalThis.dispatchEvent(new CustomEvent(SETTINGS_NAV_EVENT, {
    detail: { openInferenceStack: true, switchToLocal },
  }))
}
