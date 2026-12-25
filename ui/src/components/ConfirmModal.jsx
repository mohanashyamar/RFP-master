import PropTypes from 'prop-types'
import { useEffect, useRef } from 'react'

export function ConfirmModal({
  message,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  confirmClassName = 'px-4 py-2 text-sm font-medium text-white bg-red-600 hover:bg-red-700 rounded-lg',
  onConfirm,
  onCancel,
}) {
  const dialogRef = useRef(null)
  const cancelRef = useRef(null)

  useEffect(() => {
    const dialog = dialogRef.current
    const previous = document.activeElement
    if (dialog && !dialog.open) {
      dialog.showModal()
    }
    cancelRef.current?.focus()

    const focusableButtons = () =>
      [...(dialog?.querySelectorAll('button:not([disabled])') || [])]

    const onKeyDown = (event) => {
      if (event.key !== 'Tab') return
      const buttons = focusableButtons()
      if (buttons.length === 0) return
      const first = buttons[0]
      const last = buttons[buttons.length - 1]
      const active = document.activeElement
      if (event.shiftKey && (active === first || !dialog.contains(active))) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && (active === last || !dialog.contains(active))) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      if (dialog?.open) dialog.close()
      if (previous instanceof HTMLElement) previous.focus()
    }
  }, [])

  return (
    <dialog
      ref={dialogRef}
      className="fixed inset-0 z-50 m-0 flex h-full max-h-none w-full max-w-none items-center justify-center border-0 bg-transparent p-4 backdrop:bg-black/40"
      aria-modal="true"
      aria-labelledby="confirm-modal-message"
      onCancel={(event) => {
        event.preventDefault()
        onCancel()
      }}
    >
      <div className="mx-auto my-auto w-full max-w-sm rounded-xl bg-white p-6 shadow-xl">
        <p id="confirm-modal-message" className="mb-5 text-sm text-slate-700">{message}</p>
        <div className="flex justify-end gap-3">
          <button
            ref={cancelRef}
            type="button"
            onClick={onCancel}
            className="rounded-lg border border-slate-200 px-4 py-2 text-sm text-slate-700 hover:text-slate-900"
          >
            {cancelLabel}
          </button>
          <button type="button" onClick={onConfirm} className={confirmClassName}>
            {confirmLabel}
          </button>
        </div>
      </div>
    </dialog>
  )
}

ConfirmModal.propTypes = {
  message: PropTypes.string.isRequired,
  confirmLabel: PropTypes.string,
  cancelLabel: PropTypes.string,
  confirmClassName: PropTypes.string,
  onConfirm: PropTypes.func.isRequired,
  onCancel: PropTypes.func.isRequired,
}
