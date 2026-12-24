import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { listOrgAuditEvents } from '../../lib/org-admin-api'

export const OrgAuditEventsPanel = ({ orgId }) => {
  const [events, setEvents] = useState([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    if (!orgId) return
    setLoading(true)
    setError('')
    try {
      const res = await listOrgAuditEvents(orgId)
      setEvents(res.events || [])
    } catch (err) {
      setEvents([])
      setError(err.message || 'Could not load audit events.')
    } finally {
      setLoading(false)
    }
  }, [orgId])

  useEffect(() => {
    refresh()
  }, [refresh])

  if (!orgId) return null

  return (
    <div className="space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Recent audit events</h3>
      {loading ? <p className="text-xs text-slate-500">Loading audit events…</p> : null}
      {error ? <p className="text-xs text-red-700">{error}</p> : null}
      {!loading && !error && events.length === 0 ? (
        <p className="text-xs text-slate-500">No audit events recorded yet.</p>
      ) : null}
      {events.length > 0 ? (
        <ul className="divide-y divide-slate-100 border border-slate-200 rounded-lg">
          {events.map((event) => (
            <li key={event.id} className="px-3 py-2 text-xs text-slate-700">
              <div className="flex flex-wrap justify-between gap-2">
                <span className="font-medium text-slate-900">{event.action || 'event'}</span>
                <span className="text-slate-500">{event.event_time || ''}</span>
              </div>
              <p className="mt-1 text-slate-500">
                {[event.resource_type, event.resource_id].filter(Boolean).join(' · ') || 'No resource'}
              </p>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  )
}

OrgAuditEventsPanel.propTypes = {
  orgId: PropTypes.string,
}
