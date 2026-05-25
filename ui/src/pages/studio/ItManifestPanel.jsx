import { useState } from 'react'
import { getManifestIt } from '../../studio/api'
import PropTypes from 'prop-types'

export const ItManifestPanel = ({ projectId }) => {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [loading, setLoading] = useState(false)

  const handleToggle = async () => {
    const next = !open
    setOpen(next)
    if (next && projectId && !text) {
      setLoading(true)
      try {
        const d = await getManifestIt(projectId)
        setText(d.text || '')
      } catch {
        setText('Unable to load manifest.')
      } finally {
        setLoading(false)
      }
    }
  }

  if (!projectId) return null

  return (
    <div className="mt-6 border-t border-slate-200 pt-4">
      <button
        type="button"
        onClick={handleToggle}
        className="text-sm text-slate-500 hover:text-slate-800"
        aria-expanded={open}
      >
        {open ? 'Hide' : 'Show'} IT manifest (operators)
      </button>
      {open && (
        <pre className="mt-2 text-xs bg-slate-900 text-slate-100 p-3 rounded-lg overflow-x-auto max-h-64">
          {loading ? 'Loading…' : text}
        </pre>
      )}
    </div>
  )
}

ItManifestPanel.propTypes = {
  projectId: PropTypes.string,
}
