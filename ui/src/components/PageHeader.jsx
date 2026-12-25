import PropTypes from 'prop-types'
import { useMemo } from 'react'
import { useLocation } from 'react-router-dom'
import { useLibrary } from '../context/LibraryContext'
import { useOrg } from '../context/OrgContext'
import { useWorkspaceStructure } from '../hooks/useApiQuery'
import { Breadcrumbs } from './navigation/Breadcrumbs'
import { buildBreadcrumbs } from './navigation/build-breadcrumbs'
import { parseLibraryProjectId } from './navigation/nav-routes'

export const PageHeader = ({ title, description, actions }) => {
  const { pathname } = useLocation()
  const { organizations, activeOrgId } = useOrg()
  const { activeProjectDisplayName } = useLibrary()
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const activeOrg = organizations.find((org) => org.id === activeOrgId)
  const routeProjectId = parseLibraryProjectId(pathname)
  const libraries = (structureData?.structure?.nodes || []).filter((node) => node.project_id)
  const libraryNode = libraries.find((node) => node.project_id === routeProjectId)
  const libraryName = activeProjectDisplayName || libraryNode?.display_name

  const breadcrumbs = useMemo(
    () =>
      buildBreadcrumbs({
        pathname,
        orgName: activeOrg?.display_name,
        libraryName,
      }),
    [pathname, activeOrg?.display_name, libraryName],
  )

  return (
    <header className="mb-5 space-y-2">
      <Breadcrumbs items={breadcrumbs} />
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold text-slate-900">{title}</h1>
          {description ? <p className="mt-1 text-sm text-slate-600">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
    </header>
  )
}

PageHeader.propTypes = {
  title: PropTypes.string.isRequired,
  description: PropTypes.string,
  actions: PropTypes.node,
}
