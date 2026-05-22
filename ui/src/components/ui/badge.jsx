import PropTypes from 'prop-types'
import { cn } from '../../lib/utils'

const variants = {
  default: 'bg-slate-100 text-slate-800',
  secondary: 'bg-slate-100 text-slate-700',
  success: 'bg-emerald-100 text-emerald-800',
  outline: 'border border-slate-200 text-slate-700 bg-white',
}

export const Badge = ({ className, variant = 'default', children, ...props }) => (
  <span
    className={cn(
      'inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium',
      variants[variant] || variants.default,
      className,
    )}
    {...props}
  >
    {children}
  </span>
)

Badge.propTypes = {
  className: PropTypes.string,
  variant: PropTypes.oneOf(['default', 'secondary', 'success', 'outline']),
  children: PropTypes.node,
}
