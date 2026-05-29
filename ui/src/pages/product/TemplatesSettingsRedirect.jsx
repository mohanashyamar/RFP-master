import { Link } from 'react-router-dom'
import { useLibrary } from '../../context/LibraryContext'
import { NAV } from '../../studio/copy'

export const TemplatesSettingsRedirect = () => {
  const { activeProjectId } = useLibrary()
  const target = activeProjectId
    ? `/app/libraries/${encodeURIComponent(activeProjectId)}/design`
    : '/app/libraries'

  return (
    <div className="space-y-3 text-sm text-slate-600">
      <p className="font-medium text-slate-900">Prompt templates moved</p>
      <p>
        Prompt templates are configured per library under <strong>{NAV.libraryDesign}</strong>.
      </p>
      <Link to={target} className="text-indigo-600 hover:underline font-medium">
        Open library design →
      </Link>
    </div>
  )
}
