import PropTypes from 'prop-types'
import { OtpInput } from './OtpInput'

export const MfaChallengeField = ({
  id = 'mfa-code',
  value,
  onChange,
  useRecoveryCode,
  onToggleRecoveryCode,
  disabled = false,
  autoFocus = true,
  inputRef = null,
}) => {
  const handleToggle = () => {
    onChange('')
    onToggleRecoveryCode(!useRecoveryCode)
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={id} className="block text-sm font-medium text-slate-700">
          {useRecoveryCode ? 'Recovery code' : 'Authenticator code'}
        </label>
        <button
          type="button"
          onClick={handleToggle}
          disabled={disabled}
          className="text-xs font-medium text-indigo-600 hover:text-indigo-800 hover:underline disabled:opacity-50"
        >
          {useRecoveryCode ? 'Use authenticator code instead' : 'Use a recovery code'}
        </button>
      </div>

      {useRecoveryCode ? (
        <input
          ref={inputRef}
          id={id}
          type="text"
          inputMode="text"
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          required
          autoFocus={autoFocus}
          disabled={disabled}
          value={value}
          onChange={(e) => onChange(e.target.value.replace(/\s+/g, '').toUpperCase().slice(0, 32))}
          placeholder="XXXX-XXXX-XXXX"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-center font-mono text-base tracking-widest uppercase focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 disabled:bg-slate-100"
        />
      ) : (
        <OtpInput
          id={id}
          inputRef={inputRef}
          value={value}
          onChange={onChange}
          disabled={disabled}
          autoFocus={autoFocus}
          ariaLabel="6-digit authenticator code"
        />
      )}

      <p className="text-xs text-slate-500">
        {useRecoveryCode
          ? 'Enter one of the one-time backup recovery codes you saved during MFA setup.'
          : 'Enter the 6-digit code from your authenticator app.'}
      </p>
    </div>
  )
}

MfaChallengeField.propTypes = {
  id: PropTypes.string,
  value: PropTypes.string.isRequired,
  onChange: PropTypes.func.isRequired,
  useRecoveryCode: PropTypes.bool.isRequired,
  onToggleRecoveryCode: PropTypes.func.isRequired,
  disabled: PropTypes.bool,
  autoFocus: PropTypes.bool,
  inputRef: PropTypes.oneOfType([PropTypes.func, PropTypes.shape({ current: PropTypes.any })]),
}
