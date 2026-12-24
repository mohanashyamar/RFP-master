import PropTypes from 'prop-types'
export function Label({ children, hint }) {
  return (
    <div className="mb-1">
      <span className="text-xs font-medium text-slate-700">{children}</span>
      {hint && <span className="text-xs text-slate-500 ml-1">({hint})</span>}
    </div>
  )
}

export function Input({ value, onChange, type = 'text', placeholder, step, min, max, monospace }) {
  return (
    <input
      type={type}
      value={value ?? ''}
      onChange={e => onChange(e.target.value)}
      placeholder={placeholder}
      step={step}
      min={min}
      max={max}
      className={`w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-transparent placeholder:text-slate-300 ${monospace ? 'font-mono' : ''}`}
    />
  )
}

export function Select({ value, onChange, options }) {
  return (
    <select
      value={value ?? ''}
      onChange={e => onChange(e.target.value)}
      className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
    >
      {options.map(o => (
        <option key={typeof o === 'string' ? o : o.value} value={typeof o === 'string' ? o : o.value}>
          {typeof o === 'string' ? o : o.label}
        </option>
      ))}
    </select>
  )
}

export function Card({ title, description, children, right }) {
  return (
    <div className="bg-white border border-slate-200 rounded-xl p-6">
      <div className="flex items-start justify-between mb-5">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          {description && <p className="text-xs text-slate-500 mt-0.5">{description}</p>}
        </div>
        {right}
      </div>
      {children}
    </div>
  )
}

Card.propTypes = {
  children: PropTypes.node,
  description: PropTypes.any,
  right: PropTypes.any,
  title: PropTypes.any,
}
Input.propTypes = {
  max: PropTypes.any,
  min: PropTypes.any,
  monospace: PropTypes.any,
  onChange: PropTypes.func,
  placeholder: PropTypes.any,
  step: PropTypes.any,
  type: PropTypes.any,
  value: PropTypes.any,
}
Label.propTypes = {
  children: PropTypes.node,
  hint: PropTypes.string,
}
Select.propTypes = {
  onChange: PropTypes.func.isRequired,
  options: PropTypes.arrayOf(
    PropTypes.oneOfType([PropTypes.string, PropTypes.shape({
      value: PropTypes.string.isRequired,
      label: PropTypes.string.isRequired,
    })]),
  ).isRequired,
  value: PropTypes.string,
}
