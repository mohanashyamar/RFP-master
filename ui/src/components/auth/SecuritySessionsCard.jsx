import { APP_NAME } from '../../lib/product-brand'
import PropTypes from 'prop-types'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../ui/button'
import { useAuth } from '../../context/AuthContext'
import {
  fetchActiveSessions,
  fetchLinkedSocialProviders,
  logoutAllDevices,
  revokeActiveSession,
  unlinkSocialProvider,
} from '../../studio/auth-api'

const formatShortDate = (iso) => {
  if (!iso) return 'Unknown'
  try {
    return new Date(iso).toLocaleString()
  } catch {
    return iso
  }
}

export const SecuritySessionsCard = () => {
  const navigate = useNavigate()
  const { expireSession } = useAuth()
  const [links, setLinks] = useState([])
  const [sessions, setSessions] = useState([])
  const [loading, setLoading] = useState(true)
  const [busyId, setBusyId] = useState('')
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  const loadAll = async () => {
    setLoading(true)
    setError('')
    try {
      const [linksRes, sessRes] = await Promise.all([
        fetchLinkedSocialProviders().catch(() => ({ links: [] })),
        fetchActiveSessions().catch(() => ({ sessions: [] })),
      ])
      setLinks(linksRes?.providers || linksRes?.links || [])
      setSessions(sessRes?.sessions || [])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load security details.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadAll()
  }, [])

  const handleUnlink = async (provider) => {
    setBusyId(`unlink:${provider}`)
    setError('')
    setInfo('')
    try {
      await unlinkSocialProvider(provider)
      setInfo(`Unlinked ${provider} from your account.`)
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : `Unable to unlink ${provider}.`)
    } finally {
      setBusyId('')
    }
  }

  const handleRevokeSession = async (sessionId) => {
    setBusyId(`sess:${sessionId}`)
    setError('')
    setInfo('')
    try {
      await revokeActiveSession(sessionId)
      setInfo('Session revoked.')
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to revoke session.')
    } finally {
      setBusyId('')
    }
  }

  const handleLogoutAll = async () => {
    setBusyId('logout-all')
    setError('')
    try {
      await logoutAllDevices()
      expireSession()
      navigate('/login', { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not sign out all devices.')
      setBusyId('')
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Linked sign-in providers</h2>
          <p className="text-sm text-slate-600">
            Social accounts connected to your {APP_NAME} profile.
          </p>
        </div>

        {loading ? <p className="text-sm text-slate-500">Loading linked providers…</p> : null}

        {!loading && links.length === 0 ? (
          <p className="text-sm text-slate-500">No social providers linked yet.</p>
        ) : null}

        {!loading && links.length > 0 ? (
          <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200">
            {links.map((item) => (
              <li key={`${item.provider}-${item.subject}`} className="flex items-center justify-between gap-3 px-4 py-3">
                <div>
                  <p className="text-sm font-medium capitalize text-slate-900">{item.provider}</p>
                  {item.email ? <p className="text-xs text-slate-500">{item.email}</p> : null}
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busyId === `unlink:${item.provider}`}
                  onClick={() => handleUnlink(item.provider)}
                >
                  {busyId === `unlink:${item.provider}` ? 'Unlinking…' : 'Unlink'}
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Active sessions</h2>
            <p className="text-sm text-slate-600">
              Devices currently signed in to your account.
            </p>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={busyId === 'logout-all'}
            onClick={handleLogoutAll}
          >
            {busyId === 'logout-all' ? 'Signing out…' : 'Sign out all devices'}
          </Button>
        </div>

        {loading ? <p className="text-sm text-slate-500">Loading active sessions…</p> : null}

        {!loading && sessions.length === 0 ? (
          <p className="text-sm text-slate-500">No active sessions recorded.</p>
        ) : null}

        {!loading && sessions.length > 0 ? (
          <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200">
            {sessions.map((sess) => (
              <li key={sess.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div className="min-w-0 space-y-0.5">
                  <div className="flex items-center gap-2">
                    <p className="truncate text-sm font-medium text-slate-900">
                      {sess.user_agent ? sess.user_agent.slice(0, 72) : 'Browser session'}
                    </p>
                    {sess.is_current ? (
                      <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">
                        This device
                      </span>
                    ) : null}
                  </div>
                  <p className="text-xs text-slate-500">
                    {sess.ip_address ? `IP ${sess.ip_address} · ` : ''}
                    Last active {formatShortDate(sess.last_used_at)} · Expires {formatShortDate(sess.expires_at)}
                  </p>
                </div>
                {!sess.is_current ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={busyId === `sess:${sess.id}`}
                    onClick={() => handleRevokeSession(sess.id)}
                  >
                    {busyId === `sess:${sess.id}` ? 'Revoking…' : 'Revoke'}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}

        {info ? <p className="text-sm text-emerald-700">{info}</p> : null}
        {error ? <p role="alert" className="text-sm text-rose-700">{error}</p> : null}
      </section>
    </div>
  )
}

SecuritySessionsCard.propTypes = {}
