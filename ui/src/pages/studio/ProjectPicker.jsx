import PropTypes from 'prop-types'
export const ProjectPicker = ({
  projects,
  projectId,
  structureLabel,
  onSelect,
  busy,
}) => (
  <div className="mb-4 flex flex-wrap items-end gap-3">
    {structureLabel ? (
      <p className="text-sm text-slate-700">
        <span className="font-medium text-slate-900">Selected: </span>
        {structureLabel}
        {projectId && (
          <span className="text-slate-500 ml-2">({projectId})</span>
        )}
      </p>
    ) : (
      <label className="text-sm font-medium text-slate-700">
        <span className="block">Collection</span>
        <select
          value={projectId}
          onChange={(e) => onSelect(e.target.value)}
          disabled={busy}
          className="mt-1 block border border-slate-300 rounded-lg px-3 py-2 text-sm min-w-[12rem]"
          aria-label="Select collection library"
        >
          <option value="">— Select collection —</option>
          {projects.map((p) => (
            <option key={p.project_id} value={p.project_id}>
              {p.display_name || p.project_id}
            </option>
          ))}
        </select>
      </label>
    )}
  </div>
)

ProjectPicker.propTypes = {
  busy: PropTypes.bool,
  onSelect: PropTypes.func.isRequired,
  projectId: PropTypes.string,
  projects: PropTypes.arrayOf(PropTypes.object).isRequired,
  structureLabel: PropTypes.string,
}
