import PropTypes from 'prop-types'
import { TemplatePickerList } from './TemplatePickerList'

export const TemplatePickerPanel = ({ open, onClose, onSelect }) => {
  if (!open) return null

  return (
    <dialog
      open
      className="fixed inset-0 z-50 m-0 max-h-none max-w-none h-full w-full border-0 bg-transparent p-0"
      aria-labelledby="template-picker-title"
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
    >
      <div className="fixed inset-0 flex justify-end">
        <button
          type="button"
          className="absolute inset-0 bg-black/30"
          aria-label="Close template picker"
          onClick={onClose}
        />
        <aside className="relative h-full w-full max-w-md bg-white shadow-xl flex flex-col">
          <header className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <h2 id="template-picker-title" className="text-lg font-semibold text-slate-900">
              Prompt templates
            </h2>
            <button
              type="button"
              onClick={onClose}
              className="text-sm text-slate-600 hover:text-slate-900 px-2 py-1"
            >
              Close
            </button>
          </header>
          <div className="flex-1 overflow-y-auto p-4">
            <TemplatePickerList
              onSelect={(template) => {
                onSelect(template)
                onClose()
              }}
            />
          </div>
        </aside>
      </div>
    </dialog>
  )
}

TemplatePickerPanel.propTypes = {
  open: PropTypes.bool.isRequired,
  onClose: PropTypes.func.isRequired,
  onSelect: PropTypes.func.isRequired,
}
