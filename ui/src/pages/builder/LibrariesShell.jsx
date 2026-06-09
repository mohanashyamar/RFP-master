import { Outlet } from 'react-router-dom'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { useOrgLibraryRouteGuard } from '../../hooks/useOrgLibraryRouteGuard'

/** Layout wrapper for /libraries routes — org/library route guard only. */
export const LibrariesShell = () => {
  const { activeOrgId } = useOrg()
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const libraries = (structureData?.structure?.nodes || []).filter((n) => n.project_id)
  const { confirmDialog } = useOrgLibraryRouteGuard(libraries)
  return (
    <>
      {confirmDialog}
      <Outlet />
    </>
  )
}
