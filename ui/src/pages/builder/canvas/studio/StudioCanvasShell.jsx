import PropTypes from 'prop-types'

export const StudioCanvasShell = ({
  title,
  subtitle,
  breadcrumb,
  toolbar,
  palette,
  sidebar,
  inspector,
  playground,
  messages,
  children,
  canvasClassName = 'h-[360px]',
  fillHeight = false,
}) => (
  <div className={`space-y-4 ${fillHeight ? 'flex flex-col flex-1 min-h-0' : ''}`}>
    <div className="flex flex-wrap justify-between gap-3 items-start">
      <div className="min-w-0 space-y-1">
        {breadcrumb}
        {title && <h2 className="text-lg font-semibold text-slate-900">{title}</h2>}
        {subtitle && <p className="text-sm text-slate-600">{subtitle}</p>}
      </div>
      {toolbar}
    </div>
    {messages}
    <div className={`flex gap-0 border border-slate-200 rounded-xl overflow-hidden bg-white ${fillHeight ? 'flex-1 min-h-0' : 'min-h-[400px]'}`}>
      {palette && (
        <aside className="w-44 shrink-0 border-r border-slate-200 bg-slate-50 p-2 overflow-y-auto" aria-label="Component palette">
          {palette}
        </aside>
      )}
      {sidebar}
      <div className="flex-1 min-w-0 flex flex-col">
        <div className={`${canvasClassName} min-h-[280px] relative`}>
          {children}
        </div>
        {playground && (
          <div className="border-t border-slate-200 p-3 bg-slate-50 max-h-[280px] overflow-y-auto">
            {playground}
          </div>
        )}
      </div>
      {inspector && (
        <aside className="w-72 shrink-0 border-l border-slate-200 bg-white overflow-y-auto" aria-label="Block inspector">
          {inspector}
        </aside>
      )}
    </div>
  </div>
)

StudioCanvasShell.propTypes = {
  title: PropTypes.string,
  subtitle: PropTypes.string,
  breadcrumb: PropTypes.node,
  toolbar: PropTypes.node,
  palette: PropTypes.node,
  sidebar: PropTypes.node,
  inspector: PropTypes.node,
  playground: PropTypes.node,
  messages: PropTypes.node,
  children: PropTypes.node,
  canvasClassName: PropTypes.string,
  fillHeight: PropTypes.bool,
}
