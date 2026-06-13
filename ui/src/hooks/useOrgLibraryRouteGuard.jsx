import { useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { ConfirmModal } from '../components/ConfirmModal'
import { useOrg } from '../context/OrgContext'
import { useSafeNavigate } from './useSafeNavigate'
import { sanitizeInternalPath } from '../lib/safe-internal-path'
import { useTenantRoutes } from './useTenantRoutes'

/**
 * When active org changes, ensure route projectId belongs to that org.
 * Redirects to library list if the library is not in the new org's structure.
 */
export const useOrgLibraryRouteGuard = (libraries) => {
  const routes = useTenantRoutes()
  const { projectId: routeProjectId } = useParams()
  const navigate = useSafeNavigate(routes.libraries)
  const { activeOrgId, setActiveOrgId } = useOrg()
  const prevOrgIdRef = useRef(activeOrgId)
  const [confirmSwitch, setConfirmSwitch] = useState(null)

  useEffect(() => {
    const prev = prevOrgIdRef.current
    if (!prev || prev === activeOrgId || !routeProjectId) {
      prevOrgIdRef.current = activeOrgId
      return
    }
    const stillVisible = libraries.some((lib) => lib.project_id === routeProjectId)
    if (!stillVisible) {
      setConfirmSwitch({ prevOrgId: prev })
      return
    }
    prevOrgIdRef.current = activeOrgId
  }, [activeOrgId, routeProjectId, libraries])

  const handleConfirmSwitch = () => {
    setConfirmSwitch(null)
    toast.info('Returned to library list for the selected organization.')
    navigate(sanitizeInternalPath(routes.libraries, routes.libraries), { replace: true })
    prevOrgIdRef.current = activeOrgId
  }

  const handleCancelSwitch = () => {
    const prev = confirmSwitch?.prevOrgId
    setConfirmSwitch(null)
    if (prev) {
      setActiveOrgId(prev, { navigate: true }).catch(() => {})
    }
  }

  const confirmDialog = confirmSwitch ? (
    <ConfirmModal
      message="Switching organization closes the current library workspace. Continue?"
      confirmLabel="Continue"
      confirmClassName="px-4 py-2 text-sm font-medium text-white bg-indigo-600 hover:bg-indigo-700 rounded-lg"
      onConfirm={handleConfirmSwitch}
      onCancel={handleCancelSwitch}
    />
  ) : null

  return { confirmDialog }
}
