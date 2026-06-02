import PropTypes from 'prop-types'

/**
 * Shared visual shell for structure canvas node cards.
 */
export const CanvasNodeShell = ({
  selected,
  isDropTarget,
  isFloating,
  rootNode,
  leftAccentClass,
  statusBarClass,
  typeLabel,
  typeIcon,
  headerExtra,
  renameProps,
  title,
  subtitle,
  footer,
  handles,
  minWidth = 'min-w-[210px]',
}) => (
  <div
    className={`relative ${rootNode ? 'bg-slate-50' : 'bg-white'} rounded-xl border overflow-hidden transition-shadow ${minWidth} ${
      selected
        ? 'border-indigo-400 shadow-indigo-100 shadow-md'
        : rootNode
          ? 'border-indigo-300 shadow shadow-indigo-100'
          : 'border-slate-200 shadow-sm'
    } ${isDropTarget ? 'ring-2 ring-emerald-400 ring-offset-2' : ''} ${
      isFloating ? 'border-amber-300 border-dashed' : ''
    }`}
    {...renameProps}
  >
    {rootNode && <div className="h-1 bg-indigo-500" />}
    {statusBarClass && (
      <div
        className={`absolute left-0 top-0 bottom-0 w-1.5 ${statusBarClass}`}
        title={
          statusBarClass.includes('amber')
            ? 'Metadata may be stale — open node details for more'
            : undefined
        }
      />
    )}
    {leftAccentClass && !statusBarClass && (
      <div className={`absolute left-0 top-0 bottom-0 w-1 ${leftAccentClass}`} />
    )}
    {handles}
    <div className={`${statusBarClass || leftAccentClass ? 'pl-4' : 'px-4'} pr-4 pt-3 pb-2`}>
      <div className="flex items-center gap-1.5 mb-1 min-h-[1.25rem]">
        <span className="text-slate-500 shrink-0">{typeIcon}</span>
        <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
          {typeLabel}
        </span>
        {headerExtra}
      </div>
      {title}
      {subtitle}
    </div>
    {footer}
  </div>
)

CanvasNodeShell.propTypes = {
  selected: PropTypes.bool,
  isDropTarget: PropTypes.bool,
  isFloating: PropTypes.bool,
  rootNode: PropTypes.bool,
  leftAccentClass: PropTypes.string,
  statusBarClass: PropTypes.string,
  typeLabel: PropTypes.string.isRequired,
  typeIcon: PropTypes.node.isRequired,
  headerExtra: PropTypes.node,
  renameProps: PropTypes.object,
  title: PropTypes.node.isRequired,
  subtitle: PropTypes.node,
  footer: PropTypes.node,
  handles: PropTypes.node,
  minWidth: PropTypes.string,
}
