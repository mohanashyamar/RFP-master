import PropTypes from 'prop-types'
import { useCallback, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  getOrgIngestOps,
  listOrgIngestDlq,
  requeueOrgIngestDlqJob,
} from '../../studio/org-ingest-api'

const formatTimestamp = (unixSeconds) => {
  const value = Number(unixSeconds)
  if (!Number.isFinite(value) || value <= 0) return '—'
  return new Date(value * 1000).toLocaleString()
}

const truncateError = (text, max = 120) => {
  const value = String(text || '').trim()
  if (value.length <= max) return value
  return `${value.slice(0, max)}…`
}

export const OrgIngestDlqPanel = ({ orgId }) => {
  const queryClient = useQueryClient()
  const [requeueBusy, setRequeueBusy] = useState('')
  const {
    data: ops,
    isLoading: isOpsLoading,
    isError: isOpsError,
  } = useQuery({
    queryKey: ['org-ingest-ops', orgId],
    queryFn: () => getOrgIngestOps(orgId),
    enabled: Boolean(orgId),
    refetchInterval: 30_000,
    staleTime: 15_000,
  })

  const dlqDepth = Number(ops?.dlq_depth) || 0
  const hasFailures = dlqDepth > 0

  const { data, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ['org-ingest-dlq', orgId],
    queryFn: () => listOrgIngestDlq(orgId, 50),
    enabled: Boolean(orgId) && hasFailures,
    refetchInterval: 15_000,
  })

  const items = data?.items || []
  const failureCount = items.length || dlqDepth

  const handleRequeue = useCallback(async (jobId) => {
    if (
      !globalThis.confirm(
        `Requeue failed ingest job ${jobId}? It will return to the org ingest queue.`,
      )
    ) {
      return
    }
    setRequeueBusy(jobId)
    try {
      await requeueOrgIngestDlqJob(orgId, jobId)
      toast.success('Job requeued')
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['org-ingest-dlq', orgId] }),
        queryClient.invalidateQueries({ queryKey: ['org-ingest-ops', orgId] }),
      ])
    } catch (err) {
      toast.error(err.message || 'Requeue failed')
    } finally {
      setRequeueBusy('')
    }
  }, [orgId, queryClient])

  if (!orgId) return null
  if (isOpsLoading || isOpsError || !hasFailures) return null

  const jobLabel = failureCount === 1 ? 'job' : 'jobs'

  return (
    <section
      className="mx-4 mt-4 mb-2 border border-amber-300 bg-amber-50 rounded-xl shadow-sm"
      aria-labelledby="org-ingest-dlq-heading"
      role="alert"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 px-4 py-3 border-b border-amber-200/80">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 id="org-ingest-dlq-heading" className="text-sm font-semibold text-amber-950">
              Ingest failures require attention
            </h3>
            <span className="inline-flex items-center rounded-full bg-amber-200 px-2 py-0.5 text-xs font-medium text-amber-950">
              {failureCount} failed {jobLabel}
            </span>
          </div>
          <p className="text-xs text-amber-900 mt-1">
            These ingest jobs exhausted retries and were moved to the dead-letter queue. Fix the
            underlying issue, then requeue.
          </p>
        </div>
        <button
          type="button"
          onClick={() => refetch()}
          disabled={isFetching}
          className="shrink-0 text-xs px-2 py-1 border border-amber-300 rounded-md text-amber-950 bg-white hover:bg-amber-100 disabled:opacity-50"
        >
          {isFetching ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      {error && (
        <p className="px-4 py-3 text-sm text-red-800" role="alert">
          {error.message || 'Could not load failed ingest jobs.'}
        </p>
      )}

      {isLoading && !items.length && (
        <p className="px-4 py-3 text-sm text-amber-900">Loading failed jobs…</p>
      )}

      {items.length > 0 && (
        <div className="overflow-x-auto bg-white/70 rounded-b-xl">
          <table className="min-w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-amber-900/80 border-b border-amber-200/80">
                <th className="px-4 py-2 font-medium">Job</th>
                <th className="px-4 py-2 font-medium">Project</th>
                <th className="px-4 py-2 font-medium">Attempts</th>
                <th className="px-4 py-2 font-medium">Failed at</th>
                <th className="px-4 py-2 font-medium">Error</th>
                <th className="px-4 py-2 font-medium text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {items.map((entry) => {
                const jobId = String(entry.job_id || '')
                return (
                  <tr key={jobId} className="border-b border-amber-100 last:border-0">
                    <td className="px-4 py-2 font-mono text-xs text-slate-800">{jobId || '—'}</td>
                    <td className="px-4 py-2 text-slate-700">{entry.project_id || '—'}</td>
                    <td className="px-4 py-2 text-slate-700">{entry.attempts ?? '—'}</td>
                    <td className="px-4 py-2 text-slate-600 whitespace-nowrap">
                      {formatTimestamp(entry.moved_at)}
                    </td>
                    <td className="px-4 py-2 text-slate-600 max-w-md" title={entry.error || ''}>
                      {truncateError(entry.error)}
                    </td>
                    <td className="px-4 py-2 text-right">
                      <button
                        type="button"
                        disabled={!jobId || requeueBusy === jobId}
                        onClick={() => handleRequeue(jobId)}
                        className="text-xs px-2 py-1 border border-amber-700 text-amber-900 rounded-md hover:bg-amber-100 disabled:opacity-50"
                      >
                        {requeueBusy === jobId ? 'Requeueing…' : 'Requeue'}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

OrgIngestDlqPanel.propTypes = {
  orgId: PropTypes.string.isRequired,
}
