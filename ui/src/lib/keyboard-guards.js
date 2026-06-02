/** True when the user is typing in a form control (skip canvas hotkeys). */
export function isEditableTarget(element) {
  if (!element || !(element instanceof HTMLElement)) return false
  const tag = element.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true
  if (element.isContentEditable) return true
  return Boolean(element.closest('[contenteditable="true"]'))
}
