import PropTypes from 'prop-types'
import { Component, useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { OrgVectorDbPanel } from '../../components/vector-db/OrgVectorDbPanel'
import { IngestProgressBar } from '../../components/IngestProgressBar'
import { useOrgRole } from '../../hooks/useOrgRole'
import {
  fetchActiveVectorBackend,
  switchVectorBackend,
  useMigrationStream,
} from '../../hooks/useMigrationStream'
import { getActiveOrgId } from '../../lib/active-org-id'
import { Card, Label, Select } from './settings-ui'

const BACKEND_OPTIONS = [
  { value: 'pgvector', label: 'PostgreSQL (pgvector) — default' },
  { value: 'chroma', label: 'Chroma (HTTP)' },
  { value: 'qdrant', label: 'Qdrant' },
]

class VectorBackendErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false, message: '' }
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, message: error?.message || 'Unexpected error' }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800" role="alert">
          Vector backend selector failed: {this.state.message}
        </div>
      )
    }
    return this.props.children
  }
}

VectorBackendErrorBoundary.propTypes = {
  children: PropTypes.node.isRequired,
}

const VectorBackendSelectorInner = ({ orgId, onMigrationComplete }) => {
  const activeOrgId = orgId || getActiveOrgId()
  const { canManageStructure } = useOrgRole(activeOrgId)
  const [selectedBackend, setSelectedBackend] = useState('pgvector')
  const [uiState, setUiState] = useState('IDLE')
  const [jobId, setJobId] = useState(null)
  const [actionError, setActionError] = useState(null)

  const { data: activeData, refetch: refetchActive } = useQuery({
    queryKey: ['vector-backend', activeOrgId],
    queryFn: () => fetchActiveVectorBackend(activeOrgId),
    enabled: Boolean(activeOrgId),
    staleTime: 15_000,
  })

  const currentBackend = activeData?.backend || 'pgvector'
  const { progress, status, error: streamError } = useMigrationStream(jobId, activeOrgId)

  useEffect(() => {
    if (status !== 'COMPLETE' || uiState !== 'MIGRATING') return
    setUiState('IDLE')
    setJobId(null)
    refetchActive()
    if (onMigrationComplete) onMigrationComplete()
  }, [status, uiState, onMigrationComplete, refetchActive])

  const progressView = useMemo(() => {
    if (!progress) return null
    return {
      total: progress.total_chunks,
      completed: progress.processed_chunks,
      phase: progress.status,
      stage: `${progress.percentage ?? 0}%`,
    }
  }, [progress])

  if (!activeOrgId) {
    return (
      <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
        Select an organization to manage vector backend settings.
      </p>
    )
  }

  if (!canManageStructure) {
    return (
      <p className="text-sm text-slate-600">
        Active backend: <span className="font-medium">{currentBackend}</span>
      </p>
    )
  }

  const handleConfirmSwitch = async () => {
    if (selectedBackend === currentBackend) return
    setActionError(null)
    setUiState('CONFIRMING')
    try {
      const response = await switchVectorBackend({
        orgId: activeOrgId,
        targetBackend: selectedBackend,
      })
      if (response.status === 'COMPLETE') {
        // No data to migrate — backend was activated directly (empty org).
        setUiState('IDLE')
        refetchActive()
        if (onMigrationComplete) onMigrationComplete()
        return
      }
      setJobId(response.job_id)
      setUiState('MIGRATING')
    } catch (err) {
      setActionError(err?.message || 'Failed to start migration')
      setUiState('IDLE')
    }
  }

  const isMigrating = uiState === 'MIGRATING' || status === 'MIGRATING' || status === 'VERIFYING'
  const failed = status === 'FAILED' || Boolean(streamError) || Boolean(actionError)

  return (
    <div className="space-y-4">
      {isMigrating && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/40 backdrop-blur-[1px]"
          aria-hidden="true"
        />
      )}
      <div className={isMigrating ? 'relative z-50 space-y-4' : 'space-y-4'}>
        <div className="grid grid-cols-2 gap-4">
          <div>
            <Label>Active vector backend</Label>
            <p className="text-sm font-medium text-slate-800 capitalize">{currentBackend}</p>
          </div>
          <div>
            <Label>Switch to</Label>
            <Select
              value={selectedBackend}
              onChange={setSelectedBackend}
              options={BACKEND_OPTIONS}
              disabled={isMigrating}
            />
          </div>
        </div>
        {!isMigrating && (
          <div className="flex gap-3">
            <button
              type="button"
              onClick={handleConfirmSwitch}
              disabled={selectedBackend === currentBackend}
              className="px-4 py-2 text-sm font-medium rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              Switch database
            </button>
          </div>
        )}
        {isMigrating && (
          <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-4 space-y-2">
            <p className="text-sm font-medium text-indigo-900">
              Migrating vectors — workspace writes are paused
            </p>
            <IngestProgressBar progress={progressView} />
          </div>
        )}
        {failed && (
          <p className="text-sm text-red-700" role="alert">
            {actionError || streamError || progress?.error || 'Migration failed'}
          </p>
        )}
      </div>
    </div>
  )
}

VectorBackendSelectorInner.propTypes = {
  orgId: PropTypes.string,
  onMigrationComplete: PropTypes.func,
}

export const VectorBackendSelector = (props) => (
  <VectorBackendErrorBoundary>
    <VectorBackendSelectorInner {...props} />
  </VectorBackendErrorBoundary>
)

VectorBackendSelector.propTypes = {
  orgId: PropTypes.string,
  onMigrationComplete: PropTypes.func,
}

export const VectorBackendSettingsCard = ({ orgId, onMigrationComplete }) => (
  <Card
    title="Vector database"
    description="Choose the active vector engine. Switching runs a live migration with progress streaming."
  >
    <div className="space-y-4">
      <VectorBackendSelector orgId={orgId} onMigrationComplete={onMigrationComplete} />
      <OrgVectorDbPanel orgId={orgId} />
    </div>
  </Card>
)

VectorBackendSettingsCard.propTypes = {
  orgId: PropTypes.string,
  onMigrationComplete: PropTypes.func,
}
