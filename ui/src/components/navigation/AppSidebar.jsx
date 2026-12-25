import PropTypes from 'prop-types'
import { NavLink } from 'react-router-dom'
import { NAV } from '../../studio/copy'

const linkClass = ({ isActive }) =>
  `block rounded-lg px-3 py-2 text-sm ${
    isActive ? 'bg-indigo-600 text-white' : 'text-slate-700 hover:bg-slate-100'
  }`

const NavGroup = ({ label, children }) => (
  <div className="space-y-1">
    {label ? (
      <p className="px-3 pt-3 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
        {label}
      </p>
    ) : null}
    {children}
  </div>
)

NavGroup.propTypes = {
  label: PropTypes.string,
  children: PropTypes.node,
}

export const TenantSidebar = ({
  routes,
  showAdmin,
  canManageMembers,
  canManageSettings,
  canManageIngest,
  showGuidedSetup = true,
  onNavigate,
}) => (
  <nav className="flex flex-col gap-1" aria-label="Organization workspace" onClick={onNavigate}>
    <NavLink to={routes.home} className={linkClass} end>
      {NAV.home}
    </NavLink>
    <NavLink to={routes.search} className={linkClass}>
      {NAV.ask}
    </NavLink>
    <NavLink to={routes.evaluations} className={linkClass}>
      {NAV.evaluations}
    </NavLink>
    <NavGroup label={NAV.groupKnowledge}>
      <NavLink to={routes.libraries} className={linkClass}>
        {NAV.libraries}
      </NavLink>
      <NavLink to={routes.documents} className={linkClass}>
        {NAV.allDocuments}
      </NavLink>
      <NavLink to={routes.organizationStructure} className={linkClass}>
        {NAV.organization}
      </NavLink>
    </NavGroup>
    <NavGroup label={NAV.groupConnect}>
      <NavLink to={routes.connectors} className={linkClass}>
        {NAV.connectors}
      </NavLink>
      <NavLink to={routes.connect} className={linkClass}>
        {NAV.assistants}
      </NavLink>
    </NavGroup>
    {showAdmin ? (
      <NavGroup label={NAV.groupAdmin}>
        {canManageMembers ? (
          <NavLink to={routes.adminMembers} className={linkClass}>
            {NAV.membersRoles}
          </NavLink>
        ) : null}
        {canManageSettings ? (
          <>
            <NavLink to={routes.adminSecurity} className={linkClass}>
              {NAV.securitySso}
            </NavLink>
            <NavLink to={routes.adminModels} className={linkClass}>
              {NAV.modelsRetrieval}
            </NavLink>
            <NavLink to={routes.adminAudit} className={linkClass}>
              {NAV.audit}
            </NavLink>
          </>
        ) : null}
        {canManageIngest ? (
          <NavLink to={routes.adminIngest} className={linkClass}>
            {NAV.ingestConnectors}
          </NavLink>
        ) : null}
      </NavGroup>
    ) : null}
    {showGuidedSetup ? (
      <div className="mt-3 border-t border-slate-200 pt-3">
        <NavLink to="/onboarding" className={linkClass}>
          {NAV.guidedSetup}
        </NavLink>
      </div>
    ) : null}
  </nav>
)

TenantSidebar.propTypes = {
  routes: PropTypes.object.isRequired,
  showAdmin: PropTypes.bool,
  canManageMembers: PropTypes.bool,
  canManageSettings: PropTypes.bool,
  canManageIngest: PropTypes.bool,
  showGuidedSetup: PropTypes.bool,
  onNavigate: PropTypes.func,
}

export const VendorSidebar = ({ routes, onNavigate }) => (
  <nav className="flex flex-col gap-1" aria-label="Platform administration" onClick={onNavigate}>
    <NavGroup label={NAV.groupPlatform}>
      <NavLink to={routes.home} className={linkClass} end>
        {NAV.vendorHome}
      </NavLink>
    </NavGroup>
    <NavGroup label={NAV.groupCatalog}>
      <NavLink to={routes.models} className={linkClass}>
        {NAV.modelCatalog}
      </NavLink>
      <NavLink to={routes.vectorDb} className={linkClass}>
        {NAV.vectorDbCatalog}
      </NavLink>
    </NavGroup>
    <NavGroup label={NAV.groupAdmin}>
      <NavLink to={routes.platform} className={linkClass}>
        {NAV.platformSettings}
      </NavLink>
      <NavLink to={routes.audit} className={linkClass}>
        {NAV.auditLog}
      </NavLink>
      <NavLink to={routes.logs} className={linkClass}>
        {NAV.logs}
      </NavLink>
    </NavGroup>
  </nav>
)

VendorSidebar.propTypes = {
  routes: PropTypes.object.isRequired,
  onNavigate: PropTypes.func,
}
