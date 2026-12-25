import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { listOrgMembers, replaceOrgMembers } from '../../studio/org-api'
import { OrgInvitationsPanel } from './OrgInvitationsPanel'

const ROLE_OPTIONS = [
  { value: 'member', label: 'Member' },
  { value: 'org_admin', label: 'Org admin' },
]

const CLASS = {
  loadingText: 'text-sm text-slate-500',
  postgresText: 'text-sm text-slate-600',
  container: 'space-y-4',
  sectionTitle: 'text-sm font-medium text-slate-800',
  errorBox: 'text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2',
  memberList: 'space-y-2',
  memberRow: 'flex flex-wrap items-center gap-2 border border-slate-200 rounded-lg px-3 py-2',
  userInfo: 'flex-1 min-w-40',
  email: 'text-sm font-medium text-slate-800',
  displayName: 'text-xs text-slate-500',
  roleSelect: 'border border-slate-300 rounded-md px-2 py-1 text-sm',
  removeBtn: 'text-xs text-red-700 hover:underline',
  actions: 'flex flex-wrap gap-2',
  saveBtn: 'text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md hover:bg-indigo-700 disabled:opacity-50',
}

const memberRowKey = (member, index) => member.user_id || 'member-' + String(index)

const memberRoleLabel = (member) =>
  'Role for ' + (member.email || member.user_id || 'member')

const MemberRow = ({ member, index, onRoleChange, onRemove }) => (
  <li className={CLASS.memberRow}>
    <div className={CLASS.userInfo}>
      <p className={CLASS.email}>{member.email}</p>
      {member.display_name && (
        <p className={CLASS.displayName}>{member.display_name}</p>
      )}
    </div>
    <select
      value={member.role || 'member'}
      aria-label={memberRoleLabel(member)}
      onChange={(e) => onRoleChange(index, e.target.value)}
      className={CLASS.roleSelect}
    >
      {ROLE_OPTIONS.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
    <button
      type="button"
      onClick={() => onRemove(index)}
      className={CLASS.removeBtn}
    >
      Remove
    </button>
  </li>
)

MemberRow.propTypes = {
  member: PropTypes.shape({
    user_id: PropTypes.string,
    email: PropTypes.string,
    display_name: PropTypes.string,
    role: PropTypes.string,
  }).isRequired,
  index: PropTypes.number.isRequired,
  onRoleChange: PropTypes.func.isRequired,
  onRemove: PropTypes.func.isRequired,
}

export const OrgMembersPanel = ({ orgId }) => {
  const [members, setMembers] = useState([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [postgresRequired, setPostgresRequired] = useState(false)

  const loadMembers = useCallback(async () => {
    if (!orgId) return
    setLoading(true)
    setError('')
    setPostgresRequired(false)
    try {
      const data = await listOrgMembers(orgId)
      setMembers(data.members || [])
    } catch (err) {
      if (err?.status === 501) {
        setPostgresRequired(true)
        setMembers([])
        return
      }
      setError(err.message || 'Failed to load members')
    } finally {
      setLoading(false)
    }
  }, [orgId])

  useEffect(() => {
    loadMembers()
  }, [loadMembers])

  const handleRoleChange = (index, role) => {
    setMembers((prev) =>
      prev.map((member, idx) => (idx === index ? { ...member, role } : member)),
    )
  }

  const handleRemoveRow = (index) => {
    setMembers((prev) => prev.filter((_, idx) => idx !== index))
  }

  const handleSave = async () => {
    if (!orgId) return
    const payload = members
      .map((member) => ({
        user_id: (member.user_id || '').trim(),
        role: member.role || 'member',
      }))
      .filter((member) => member.user_id)
    setSaving(true)
    setError('')
    try {
      const data = await replaceOrgMembers(orgId, payload)
      setMembers(data.members || [])
      toast.success('Organization members updated')
    } catch (err) {
      setError(err.message || 'Failed to save members')
      toast.error(err.message || 'Failed to save members')
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return <p className={CLASS.loadingText}>Loading members...</p>
  }

  if (postgresRequired) {
    return (
      <p className={CLASS.postgresText}>
        Member management requires Postgres identity storage (PROJECT_STORE=postgres).
      </p>
    )
  }

  const saveLabel = saving ? 'Saving...' : 'Save role changes'

  return (
    <div className={CLASS.container}>
      {error && (
        <p className={CLASS.errorBox}>
          {error}
        </p>
      )}
      <OrgInvitationsPanel orgId={orgId} />
      <p className={CLASS.sectionTitle}>Members</p>
      <ul className={CLASS.memberList}>
        {members.map((member, index) => (
          <MemberRow
            key={memberRowKey(member, index)}
            member={member}
            index={index}
            onRoleChange={handleRoleChange}
            onRemove={handleRemoveRow}
          />
        ))}
      </ul>
      <div className={CLASS.actions}>
        <button
          type="button"
          disabled={saving}
          onClick={handleSave}
          className={CLASS.saveBtn}
        >
          {saveLabel}
        </button>
      </div>
    </div>
  )
}

OrgMembersPanel.propTypes = {
  orgId: PropTypes.string,
}
