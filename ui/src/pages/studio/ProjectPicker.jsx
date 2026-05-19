export const ProjectPicker = ({
  projects,
  projectId,
  onSelect,
  onDuplicate,
  busy,
}) => (
  <div className="mb-4 flex flex-wrap items-end gap-3">
    <label className="text-sm font-medium text-slate-700">
      Knowledge base
      <select
        value={projectId}
        onChange={(e) => onSelect(e.target.value)}
        className="mt-1 block border border-slate-300 rounded-lg px-3 py-2 text-sm min-w-[12rem]"
        aria-label="Select knowledge base"
      >
        <option value="">— Select —</option>
        {projects.map((p) => (
          <option key={p.project_id} value={p.project_id}>
            {p.display_name || p.project_id}
          </option>
        ))}
      </select>
    </label>
    {projectId && (
      <button
        type="button"
        disabled={busy}
        onClick={onDuplicate}
        className="text-sm text-indigo-600 hover:underline disabled:opacity-50"
      >
        Duplicate
      </button>
    )}
  </div>
)
