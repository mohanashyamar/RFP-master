import PropTypes from 'prop-types'
import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Button } from '../ui/button'
import { provisionModel, searchHubModels } from '../../studio/model-catalog-api'

const TASK_BY_CLASS = {
  offline_embedding: 'feature-extraction',
  offline_reranking: 'text-classification',
}

const formatCount = (value) => {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return Number(value).toLocaleString()
}

export const VendorModelDiscover = ({ modelClass, onProvisioned }) => {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [searchError, setSearchError] = useState('')
  const [searching, setSearching] = useState(false)
  const [deployingId, setDeployingId] = useState('')

  const deployMutation = useMutation({
    mutationFn: (repoId) =>
      provisionModel({
        repo_id: repoId,
        model_class: modelClass,
        start_download: true,
      }),
    onSuccess: () => {
      onProvisioned?.()
    },
  })

  const handleSearch = async (event) => {
    event.preventDefault()
    const text = query.trim()
    if (!text) return
    setSearching(true)
    setSearchError('')
    try {
      const task = TASK_BY_CLASS[modelClass]
      const res = await searchHubModels(text, { task, modelClass, limit: 20 })
      setResults(res.models || [])
    } catch (err) {
      setResults([])
      setSearchError(err?.message || 'Hub search failed')
    } finally {
      setSearching(false)
    }
  }

  const handleDeploy = async (repoId) => {
    setDeployingId(repoId)
    try {
      await deployMutation.mutateAsync(repoId)
    } catch (err) {
      setSearchError(err?.message || 'Provision failed')
    } finally {
      setDeployingId('')
    }
  }

  return (
    <div className="space-y-4">
      <form className="flex flex-wrap gap-2" onSubmit={handleSearch}>
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search Hugging Face Hub…"
          className="flex-1 min-w-[200px] rounded-lg border border-slate-300 px-3 py-2 text-sm"
          aria-label="Search Hugging Face Hub"
        />
        <Button type="submit" disabled={searching || !query.trim()}>
          {searching ? 'Searching…' : 'Search'}
        </Button>
      </form>
      {searchError && (
        <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" role="alert">
          {searchError}
        </p>
      )}
      {!results.length && !searchError && (
        <p className="text-sm text-slate-500">Search the Hub to discover models to deploy on this platform.</p>
      )}
      <ul className="border border-slate-200 rounded-xl bg-white divide-y divide-slate-100">
        {results.map((item) => {
          const repoId = item.repo_id || item.id
          const registered = Boolean(item.already_registered || item.registered)
          return (
            <li key={repoId} className="px-4 py-4 flex flex-col sm:flex-row sm:items-center gap-3">
              <div className="min-w-0 flex-1">
                <p className="font-medium text-slate-900 text-sm truncate">{item.display_name || repoId}</p>
                <p className="text-xs text-slate-500 font-mono truncate">{repoId}</p>
                <p className="text-xs text-slate-500 mt-1">
                  {formatCount(item.downloads)} downloads · {formatCount(item.likes)} likes
                  {item.pipeline_tag ? ` · ${item.pipeline_tag}` : ''}
                </p>
              </div>
              <Button
                type="button"
                size="sm"
                disabled={registered || deployingId === repoId}
                onClick={() => handleDeploy(repoId)}
              >
                {registered ? 'Registered' : deployingId === repoId ? 'Deploying…' : 'Deploy'}
              </Button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

VendorModelDiscover.propTypes = {
  modelClass: PropTypes.oneOf(['offline_embedding', 'offline_reranking']).isRequired,
  onProvisioned: PropTypes.func,
}
