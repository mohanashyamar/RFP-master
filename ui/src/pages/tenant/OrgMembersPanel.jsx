import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { inviteOrgMember, listOrgMembers, replaceOrgMembers } from '../../studio/org-api'

const ROLE_OPTIONS = [
  { value: 'member', label: 'Member' },
  { value: 'org_admin', label: 'Org admin' },
]

const CLASS = {
  loadingText: 'text-sm text-slate-500',
  postgresText: 'text-sm text-slate-600',
  container: 'space-y-4',
  sectionTitle: 'text-sm font-medium text-slate-800',
  inviteBox: 'space-y-3 rounded-lg border border-slate-200 p-3',
  inviteRow: 'flex flex-wrap items-end gap-2',
  label: 'block text-xs font-medium text-slate-600',
  input: 'mt-1 w-full min-w-40 border border-slate-300 rounded-md px-2 py-1 text-sm',
  inviteBtn: 'text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md hover:bg-indigo-700 disabled:opacity-50',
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
  const [inviting, setInviting] = useState(false)
  const [error, setError] = useState('')
  const [postgresRequired, setPostgresRequired] = useState(false)
  const [inviteEmail, setInviteEmail] = useState('')
  const [invitePassword, setInvitePassword] = useState('')
  const [inviteRole, setInviteRole] = useState('member')
  const [invitedMcpSecret, setInvitedMcpSecret] = useState('')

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

  const handleInvite = async (event) => {
    event.preventDefault()
    if (!orgId) return
    const email = inviteEmail.trim()
    if (!email) return
    setInviting(true)
    setError('')
    setInvitedMcpSecret('')
    try {
      const body = { email, role: inviteRole }
      const password = invitePassword.trim()
      if (password) body.password = password
      const data = await inviteOrgMember(orgId, body)
      if (data?.mcp_api_key?.key_secret) {
        setInvitedMcpSecret(data.mcp_api_key.key_secret)
        toast.success('Member invited — copy their MCP API key now')
      } else {
        toast.success('Member invited')
      }
      if (data?.member) {
        setMembers((prev) => {
          const without = prev.filter((member) => member.user_id !== data.member.user_id)
          return [...without, data.member]
        })
      } else {
        await loadMembers()
      }
      setInviteEmail('')
      setInvitePassword('')
    } catch (err) {
      const message = err.message || 'Failed to invite member'
      setError(message)
      toast.error(message)
    } finally {
      setInviting(false)
    }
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
      <form className={CLASS.inviteBox} onSubmit={handleInvite}>
        <p className={CLASS.sectionTitle}>Invite member by email</p>
        <div className={CLASS.inviteRow}>
          <label className="flex-1 min-w-40">
            <span className={CLASS.label}>Email</span>
            <input
              type="email"
              required
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
              className={CLASS.input}
              aria-label="Invite email"
            />
          </label>
          <label className="flex-1 min-w-40">
            <span className={CLASS.label}>Initial password (new users)</span>
            <input
              type="password"
              value={invitePassword}
              onChange={(e) => setInvitePassword(e.target.value)}
              className={CLASS.input}
              aria-label="Initial password for new user"
              autoComplete="new-password"
            />
          </label>
          <label>
            <span className={CLASS.label}>Role</span>
            <select
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value)}
              className={CLASS.input}
              aria-label="Invite role"
            >
              {ROLE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <button type="submit" disabled={inviting} className={CLASS.inviteBtn}>
            {inviting ? 'Inviting…' : 'Invite'}
          </button>
        </div>
        <p className="text-xs text-slate-500">
          New users need an initial password (they will be prompted to change it). Existing users
          only need their email. An MCP API key is provisioned by default — copy it from the box
          below when shown.
        </p>
        {invitedMcpSecret && (
          <div className="space-y-1">
            <p className="text-xs font-medium text-emerald-800">Invite MCP API key (shown once)</p>
            <div className="text-xs bg-slate-900 text-slate-100 rounded-lg px-3 py-2 font-mono break-all">
              {invitedMcpSecret}
            </div>
          </div>
        )}
      </form>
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
