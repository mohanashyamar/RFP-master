import PropTypes from 'prop-types'

const sanitizeOtpDigits = (raw, length) =>
  String(raw || '')
    .replace(/[^\d]/g, '')
    .slice(0, length)

export const OtpInput = ({
  id = 'otp-code',
  value,
  onChange,
  length = 6,
  placeholder = '000000',
  disabled = false,
  autoFocus = false,
  inputRef = null,
  ariaLabel = '6-digit verification code',
  className = '',
}) => {
  const handleChange = (event) => {
    onChange(sanitizeOtpDigits(event.target.value, length))
  }

  const handlePaste = (event) => {
    const pasted = event.clipboardData?.getData('text') || ''
    if (!pasted) return
    event.preventDefault()
    onChange(sanitizeOtpDigits(pasted, length))
  }

  return (
    <input
      ref={inputRef}
      id={id}
      type="text"
      inputMode="numeric"
      autoComplete="one-time-code"
      pattern={`[0-9]{${length}}`}
      maxLength={length}
      required
      autoFocus={autoFocus}
      disabled={disabled}
      aria-label={ariaLabel}
      value={value}
      onChange={handleChange}
      onPaste={handlePaste}
      placeholder={placeholder}
      className={`w-full rounded-lg border border-slate-300 px-3 py-2 text-center font-mono text-lg tracking-[0.35em] focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 disabled:bg-slate-100 ${className}`}
    />
  )
}

OtpInput.propTypes = {
  id: PropTypes.string,
  value: PropTypes.string.isRequired,
  onChange: PropTypes.func.isRequired,
  length: PropTypes.number,
  placeholder: PropTypes.string,
  disabled: PropTypes.bool,
  autoFocus: PropTypes.bool,
  inputRef: PropTypes.oneOfType([PropTypes.func, PropTypes.shape({ current: PropTypes.any })]),
  ariaLabel: PropTypes.string,
  className: PropTypes.string,
}
