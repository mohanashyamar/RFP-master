import PropTypes from 'prop-types'

export function BenchTabBar({ tabs, tab, onTabClick, cloudActive }) {
  const activeClass = cloudActive
    ? 'border-sky-600 text-sky-700'
    : 'border-indigo-600 text-indigo-600'
  return (
    <div className="max-w-4xl mx-auto px-6 flex gap-1 flex-wrap">
      {tabs.map((item) => (
        <button
          key={item.id}
          type="button"
          onClick={() => onTabClick(item.id)}
          className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors ${
            tab === item.id ? activeClass : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          {item.label}
        </button>
      ))}
    </div>
  )
}

BenchTabBar.propTypes = {
  tabs: PropTypes.arrayOf(
    PropTypes.shape({
      id: PropTypes.string.isRequired,
      label: PropTypes.string.isRequired,
    })
  ).isRequired,
  tab: PropTypes.string.isRequired,
  onTabClick: PropTypes.func.isRequired,
  cloudActive: PropTypes.bool.isRequired,
}
