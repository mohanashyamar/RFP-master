import PropTypes from 'prop-types'

export const DEFAULT_PASSWORD_POLICY = {
  min_length: 15,
  require_numbers: false,
  require_uppercase: false,
  require_special: false,
}

export const evaluatePasswordPolicy = (password, policy = DEFAULT_PASSWORD_POLICY) => {
  const value = password || ''
  const minLength = Number(policy?.min_length) || DEFAULT_PASSWORD_POLICY.min_length
  const rules = [
    {
      id: 'min_length',
      label: `At least ${minLength} characters`,
      met: value.length >= minLength,
    },
  ]
  if (policy?.require_uppercase) {
    rules.push({
      id: 'uppercase',
      label: 'At least one uppercase letter',
      met: /[A-Z]/.test(value),
    })
  }
  if (policy?.require_numbers) {
    rules.push({
      id: 'numbers',
      label: 'At least one number',
      met: /\d/.test(value),
    })
  }
  if (policy?.require_special) {
    rules.push({
      id: 'special',
      label: 'At least one special character',
      met: /[^A-Za-z0-9]/.test(value),
    })
  }
  return {
    rules,
    allMet: rules.every((rule) => rule.met),
  }
}

export const PasswordRequirements = ({ password, policy = DEFAULT_PASSWORD_POLICY }) => {
  const { rules } = evaluatePasswordPolicy(password, policy)
  const hasInput = Boolean(password && password.length > 0)

  return (
    <ul className="mt-2 space-y-1 text-xs" aria-label="Password requirements">
      {rules.map((rule) => {
        const tone = rule.met
          ? 'text-emerald-700'
          : hasInput
            ? 'text-slate-600'
            : 'text-slate-500'
        return (
          <li key={rule.id} className={`flex items-center gap-1.5 ${tone}`}>
            <span aria-hidden="true" className="font-semibold">
              {rule.met ? '✓' : '•'}
            </span>
            <span>{rule.label}</span>
          </li>
        )
      })}
    </ul>
  )
}

PasswordRequirements.propTypes = {
  password: PropTypes.string.isRequired,
  policy: PropTypes.shape({
    min_length: PropTypes.number,
    require_numbers: PropTypes.bool,
    require_uppercase: PropTypes.bool,
    require_special: PropTypes.bool,
  }),
}

export default PasswordRequirements
