import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  createOrgRole,
  deleteOrgRole,
  listOrgRoles,
  patchOrgRole,
} from '../../lib/org-admin-api'

const PERMISSION_OPTIONS = [
  { key: 'structure:manage', label: 'Manage libraries and structure' },
  { key: 'members:manage', label: 'Manage members' },
  { key: 'settings:manage', label: 'Manage organization settings' },
  { key: 'ingest:manage', label: 'Manage ingest configuration' },
]

export const OrgRolesPanel = ({ orgId, readOnly }) => {
  const [roles, setRoles] = useState([])
  const [roleKey, setRoleKey] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [permissions, setPermissions] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await listOrgRoles(orgId)
    setRoles(res.roles || [])
  }, [orgId])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  const togglePermission = (perm) => {
    setPermissions((current) =>
      current.includes(perm) ? current.filter((item) => item !== perm) : [...current, perm],
    )
  }

  const handleCreate = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await createOrgRole(orgId, {
        role_key: roleKey.trim(),
        display_name: displayName.trim(),
        permissions,
      })
      setRoleKey('')
      setDisplayName('')
      setPermissions([])
      await refresh()
      setMessage('Custom role created.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (key) => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    try {
      await deleteOrgRole(orgId, key)
      await refresh()
      setMessage('Custom role deleted.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleToggleRolePermission = async (role, perm) => {
    if (!orgId || readOnly) return
    const next = role.permissions.includes(perm)
      ? role.permissions.filter((item) => item !== perm)
      : [...role.permissions, perm]
    setBusy(true)
    setError('')
    try {
      await patchOrgRole(orgId, role.role_key, { permissions: next })
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!orgId) return null

  return (
    <div className="border border-slate-200 rounded-lg p-3 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Custom roles</h3>
      <p className="text-xs text-slate-500">
        Define additional roles with granular permissions. Built-in roles: member, org_admin.
      </p>
      {error && <p className="text-xs text-red-700">{error}</p>}
      {message && <p className="text-xs text-emerald-700">{message}</p>}
      <ul className="space-y-2">
        {roles.map((role) => (
          <li key={role.id} className="border border-slate-100 rounded-md p-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium text-slate-800">
                {role.display_name} ({role.role_key})
              </span>
              {!readOnly && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => handleDelete(role.role_key)}
                  className="text-red-600 hover:underline disabled:opacity-50"
                >
                  Delete
                </button>
              )}
            </div>
            <div className="mt-2 flex flex-wrap gap-2">
              {PERMISSION_OPTIONS.map((opt) => (
                <label key={opt.key} className="flex items-center gap-1 text-slate-600">
                  <input
                    type="checkbox"
                    checked={role.permissions.includes(opt.key)}
                    disabled={readOnly || busy}
                    onChange={() => handleToggleRolePermission(role, opt.key)}
                  />
                  {opt.label}
                </label>
              ))}
            </div>
          </li>
        ))}
        {roles.length === 0 && <li className="text-xs text-slate-500">No custom roles yet.</li>}
      </ul>
      {!readOnly && (
        <div className="border-t border-slate-100 pt-3 space-y-2">
          <p className="text-xs font-medium text-slate-600">Create role</p>
          <div className="grid gap-2 sm:grid-cols-2">
            <input
              type="text"
              value={roleKey}
              onChange={(e) => setRoleKey(e.target.value)}
              placeholder="role_key"
              className="text-sm border border-slate-300 rounded-md px-2 py-1"
            />
            <input
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="Display name"
              className="text-sm border border-slate-300 rounded-md px-2 py-1"
            />
          </div>
          <div className="flex flex-wrap gap-2">
            {PERMISSION_OPTIONS.map((opt) => (
              <label key={opt.key} className="flex items-center gap-1 text-xs text-slate-600">
                <input
                  type="checkbox"
                  checked={permissions.includes(opt.key)}
                  onChange={() => togglePermission(opt.key)}
                />
                {opt.label}
              </label>
            ))}
          </div>
          <button
            type="button"
            disabled={busy || !roleKey.trim() || !displayName.trim()}
            onClick={handleCreate}
            className="text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md disabled:opacity-50"
          >
            Create role
          </button>
        </div>
      )}
    </div>
  )
}

OrgRolesPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgRolesPanel.defaultProps = {
  orgId: null,
  readOnly: false,
}
