import PropTypes from 'prop-types'
const STATES = {
  done:     { icon: '✅', cls: 'text-emerald-700' },
  warn:     { icon: '⚠️', cls: 'text-amber-600' },
  todo:     { icon: '○', cls: 'text-slate-500' },
}

function Step({ num, label, state, onClick }) {
  const { icon, cls } = STATES[state] || STATES.todo
  return (
    <button
      type="button"
      className={`flex items-center gap-1.5 text-sm font-medium ${cls} hover:opacity-75 transition-opacity`}
      onClick={onClick}
      title={`Step ${num}: ${label}`}
    >
      <span className="text-base leading-none">{icon}</span>
      <span>{num}. {label}</span>
    </button>
  )
}

export function SetupGuideStrip({ dbState = 'todo', orgState = 'todo', modelsState = 'todo', connectState = 'todo', onStepClick }) {
  return (
    <div className="flex items-center gap-1 px-4 py-2 bg-slate-50 border-b border-slate-200 text-xs">
      <span className="text-slate-500 font-medium mr-2">Platform setup:</span>
      <Step num={1} label="Database" state={dbState} onClick={() => onStepClick?.('db')} />
      <span className="text-slate-300 mx-1">→</span>
      <Step num={2} label="Organization" state={orgState} onClick={() => onStepClick?.('org')} />
      <span className="text-slate-300 mx-1">→</span>
      <Step num={3} label="Models" state={modelsState} onClick={() => onStepClick?.('models')} />
      <span className="text-slate-300 mx-1">→</span>
      <Step num={4} label="Connect" state={connectState} onClick={() => onStepClick?.('connect')} />
    </div>
  )
}

SetupGuideStrip.propTypes = {
  connectState: PropTypes.string,
  dbState: PropTypes.string,
  modelsState: PropTypes.string,
  onStepClick: PropTypes.func,
  orgState: PropTypes.string,
}
Step.propTypes = {
  label: PropTypes.string.isRequired,
  num: PropTypes.number.isRequired,
  onClick: PropTypes.func.isRequired,
  state: PropTypes.string.isRequired,
}
