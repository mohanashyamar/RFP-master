import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import {
  createOrgInvitation,
  listOrgInvitations,
  resendOrgInvitation,
  revokeOrgInvitation,
} from '../../studio/org-api'

const ROLE_OPTIONS = [
  { value: 'member', label: 'Member' },
  { value: 'org_admin', label: 'Org admin' },
]

export const OrgInvitationsPanel = ({ orgId }) => {
  const [invitations, setInvitations] = useState([])
  const [email, setEmail] = useState('')
  const [role, setRole] = useState('member')
  const [acceptUrl, setAcceptUrl] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const loadInvitations = useCallback(async () => {
    if (!orgId) return
    try {
      const data = await listOrgInvitations(orgId)
      setInvitations(data.invitations || [])
    } catch (err) {
      if (err?.status === 501) {
        setInvitations([])
        return
      }
      setError(err.message || 'Failed to load invitations')
    }
  }, [orgId])

  useEffect(() => {
    loadInvitations()
  }, [loadInvitations])

  const showDelivery = (data) => {
    const url = data?.accept_url || ''
    setAcceptUrl(url)
    if (url) {
      toast.success('Invitation created — copy the link and send it to the invitee')
    }
  }

  const handleInvite = async (event) => {
    event.preventDefault()
    const trimmed = email.trim()
    if (!orgId || !trimmed) return
    setBusy(true)
    setError('')
    setAcceptUrl('')
    try {
      const data = await createOrgInvitation(orgId, { email: trimmed, role })
      showDelivery(data)
      setEmail('')
      await loadInvitations()
    } catch (err) {
      const message = err.message || 'Failed to invite member'
      setError(message)
      toast.error(message)
    } finally {
      setBusy(false)
    }
  }

  const handleResend = async (invitationId) => {
    if (!orgId) return
    setBusy(true)
    setError('')
    try {
      const data = await resendOrgInvitation(orgId, invitationId)
      showDelivery(data)
      await loadInvitations()
    } catch (err) {
      const message = err.message || 'Failed to resend invitation'
      setError(message)
      toast.error(message)
    } finally {
      setBusy(false)
    }
  }

  const handleRevoke = async (invitationId) => {
    if (!orgId) return
    setBusy(true)
    setError('')
    try {
      await revokeOrgInvitation(orgId, invitationId)
      setAcceptUrl('')
      toast.success('Invitation revoked')
      await loadInvitations()
    } catch (err) {
      const message = err.message || 'Failed to revoke invitation'
      setError(message)
      toast.error(message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-3">
      {error && (
        <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
          {error}
        </p>
      )}
      <form className="space-y-3 rounded-lg border border-slate-200 p-3" onSubmit={handleInvite}>
        <p className="text-sm font-medium text-slate-800">Invite member by email</p>
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex-1 min-w-40">
            <span className="block text-xs font-medium text-slate-600">Email</span>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full min-w-40 border border-slate-300 rounded-md px-2 py-1 text-sm"
              aria-label="Invite email"
            />
          </label>
          <label>
            <span className="block text-xs font-medium text-slate-600">Role</span>
            <select
              value={role}
              onChange={(e) => setRole(e.target.value)}
              className="mt-1 w-full min-w-40 border border-slate-300 rounded-md px-2 py-1 text-sm"
              aria-label="Invite role"
            >
              {ROLE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="submit"
            disabled={busy}
            className="text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md hover:bg-indigo-700 disabled:opacity-50"
          >
            {busy ? 'Inviting…' : 'Invite'}
          </button>
        </div>
        <p className="text-xs text-slate-500">
          The invitee sets their own password or signs in with SSO. No email is sent from this
          deployment — copy the invitation link and deliver it yourself. The link is shown once.
        </p>
        {acceptUrl && (
          <div className="space-y-1">
            <p className="text-xs font-medium text-amber-800">Secret invitation link (shown once — share directly with the invitee only)</p>
            <div className="text-xs bg-slate-900 text-slate-100 rounded-lg px-3 py-2 font-mono break-all">
              {acceptUrl}
            </div>
          </div>
        )}
      </form>
      <p className="text-sm font-medium text-slate-800">Pending invitations</p>
      {invitations.length === 0 ? (
        <p className="text-xs text-slate-500">No pending invitations.</p>
      ) : (
        <ul className="space-y-2">
          {invitations.map((invitation) => (
            <li
              key={invitation.id}
              className="flex flex-wrap items-center gap-2 border border-slate-200 rounded-lg px-3 py-2"
            >
              <div className="flex-1 min-w-40">
                <p className="text-sm font-medium text-slate-800">{invitation.email}</p>
                <p className="text-xs text-slate-500">{invitation.role}</p>
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() => handleResend(invitation.id)}
                className="text-xs text-indigo-700 hover:underline"
              >
                Resend
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => handleRevoke(invitation.id)}
                className="text-xs text-red-700 hover:underline"
              >
                Revoke
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

OrgInvitationsPanel.propTypes = {
  orgId: PropTypes.string,
}
