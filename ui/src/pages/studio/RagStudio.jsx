import { useCallback, useEffect, useState } from 'react'
import PropTypes from 'prop-types'
import { StatusStrip } from './StatusStrip'
import { ProjectPicker } from './ProjectPicker'
import { StudioFilesStep } from './StudioFilesStep'
import { StudioStructureStep } from './StudioStructureStep'
import { StudioTryConnect } from './StudioTryConnect'
import { ItManifestPanel } from './ItManifestPanel'
import { COPY, CORPUS_TAG_FIELDS, FILE_GROUPS, STEPS } from '../../studio/copy'
import { mapIssueToUser } from '../../studio/messages'
import {
  applyProject,
  fetchCapabilities,
  fetchStacks,
  getProject,
  listProjects,
  setStack,
  updateProject,
} from '../../studio/api'
import { useOrg } from '../../context/OrgContext'
import {
  getStorageProfiles,
  getStructure,
  patchOrganization,
} from '../../studio/workspace-api'

const emptyCorpusTags = () =>
  Object.fromEntries(CORPUS_TAG_FIELDS.map(({ key }) => [key, '']))

const mergeCorpusTags = (defaults, existing) => ({
  ...emptyCorpusTags(),
  ...Object.fromEntries(
    CORPUS_TAG_FIELDS.map(({ key }) => [key, String(existing?.[key] || defaults?.[key] || '')]),
  ),
})

export default function RagStudio({ initialStep = 1 }) {
  const { activeOrgId } = useOrg()
  const [step, setStep] = useState(initialStep)
  const [stacks, setStacks] = useState([])
  const [projects, setProjects] = useState([])
  const [warnings, setWarnings] = useState([])
  const [projectId, setProjectId] = useState('')
  const [orgDisplayName, setOrgDisplayName] = useState('')
  const [selectedNodeId, setSelectedNodeId] = useState(null)
  const [structureLabel, setStructureLabel] = useState('')
  const [hasCollections, setHasCollections] = useState(false)
  const [storageProfiles, setStorageProfiles] = useState([])
  const [storageProfile, setStorageProfile] = useState('local')
  const [selectedStack, setSelectedStack] = useState('balanced')
  const [extensions, setExtensions] = useState(() =>
    FILE_GROUPS.flatMap((g) => g.extensions),
  )
  const [status, setStatus] = useState('ready')
  const [indexed, setIndexed] = useState(false)
  const [hasFiles, setHasFiles] = useState(false)
  const [issues, setIssues] = useState([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [corpusTags, setCorpusTags] = useState(emptyCorpusTags)
  const [enrichMetadata, setEnrichMetadata] = useState(false)
  const [canEnrich, setCanEnrich] = useState(false)
  const [lastIndexedAt, setLastIndexedAt] = useState('')
  const [pdfTableMode, setPdfTableMode] = useState('auto')

  const storageProfileLabel =
    storageProfiles.find((p) => p.id === storageProfile)?.label || COPY.step2StorageLocal

  const refreshProjectList = useCallback(async () => {
    const data = await listProjects(activeOrgId)
    setProjects(data.projects || [])
  }, [activeOrgId])

  const refreshProject = useCallback(async (id, signal) => {
    if (!id) return
    const data = await getProject(id, signal ? { signal } : {})
    if (signal?.aborted) return
    setStatus(data.status || 'ready')
    setIssues(data.issues || [])
    setIndexed(Boolean(data.project?.index_fingerprint?.ingested_at))
    setLastIndexedAt(data.project?.index_fingerprint?.ingested_at || '')
    setSelectedStack(data.project?.search_stack || 'balanced')
    const exts = data.project?.corpus?.allowed_extensions
    if (exts?.length) setExtensions(exts)
    const tags = data.project?.corpus?.tags || {}
    setCorpusTags((prev) => mergeCorpusTags({}, { ...prev, ...tags }))
    setEnrichMetadata(Boolean(data.project?.ingest?.enrich_metadata))
    setPdfTableMode(data.project?.ingest?.pdf_table_mode || 'auto')
  }, [])

  const loadWorkspaceMeta = useCallback(async (signal) => {
    const [structData, profileData] = await Promise.all([
      getStructure(activeOrgId),
      getStorageProfiles(),
    ])
    if (signal?.aborted) return
    const org = structData.structure?.organization || {}
    setOrgDisplayName(org.display_name || '')
    setStorageProfile(org.storage_profile || profileData.default || 'local')
    setStorageProfiles(profileData.profiles || [])
    const nodes = structData.structure?.nodes || []
    const collections = nodes.filter((n) => n.type === 'collection')
    setHasCollections(collections.length > 0)
    if (!projectId && collections[0]?.project_id) {
      setProjectId(collections[0].project_id)
      await refreshProject(collections[0].project_id)
    }
  }, [projectId, refreshProject])

  useEffect(() => {
    setStep(initialStep)
  }, [initialStep])

  useEffect(() => {
    fetchStacks().then((data) => {
      setStacks(data.stacks || [])
      setSelectedStack(data.default_stack_id || 'balanced')
    })
    fetchCapabilities()
      .then((cap) => {
        setWarnings(cap.warnings || [])
        setCanEnrich(Boolean(cap.llm_configured))
      })
      .catch(() => {})
    refreshProjectList().catch(() => {})
    const controller = new AbortController()
    loadWorkspaceMeta(controller.signal).catch(() => {})
    return () => controller.abort()
  }, [activeOrgId, loadWorkspaceMeta, refreshProjectList])

  useEffect(() => {
    if (!projectId) return undefined
    const controller = new AbortController()
    refreshProject(projectId, controller.signal).catch(() => {})
    return () => controller.abort()
  }, [projectId, refreshProject])

  const handleSaveOrganization = async () => {
    if (!orgDisplayName.trim()) throw new Error('Enter an organization name.')
    await patchOrganization({
      display_name: orgDisplayName.trim(),
      storage_profile: storageProfile,
    })
  }

  const handleCollectionSelect = useCallback(
    async (id, defaultTags) => {
      setProjectId(id)
      setCorpusTags(mergeCorpusTags(defaultTags, {}))
      await refreshProject(id)
    },
    [refreshProject],
  )

  const handleSelectStructureNode = (nodeId, label) => {
    setSelectedNodeId(nodeId)
    if (label) setStructureLabel(label)
  }

  const handleStackChange = async (stackId) => {
    setSelectedStack(stackId)
    if (!projectId) return
    setBusy(true)
    try {
      const data = await setStack(projectId, stackId)
      setStatus(data.status)
      setIssues(data.issues || [])
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleApply = async () => {
    if (!projectId) return
    setBusy(true)
    setError('')
    try {
      const data = await applyProject(projectId)
      setStatus(data.status)
      setIssues(data.issues || [])
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const toggleExtension = (ext) => {
    setExtensions((prev) =>
      prev.includes(ext) ? prev.filter((x) => x !== ext) : [...prev, ext],
    )
  }

  const persistFilesManifest = async () => {
    if (!projectId) return
    const tags = Object.fromEntries(
      CORPUS_TAG_FIELDS.map(({ key }) => [key, (corpusTags[key] || '').trim()]),
    )
    await updateProject(projectId, {
      corpus: { allowed_extensions: extensions, tags },
      ingest: { enrich_metadata: enrichMetadata, pdf_table_mode: pdfTableMode },
    })
  }

  const renderStep = () => {
    if (step === 1) {
      return (
        <section className="space-y-4">
          <h2 className="text-lg font-semibold text-slate-900">{COPY.step1Title}</h2>
          <p className="text-sm text-slate-600">{COPY.step1Hint}</p>
          <label className="block text-sm font-medium text-slate-700" htmlFor="org-name">
            Organization name
          </label>
          <input
            id="org-name"
            type="text"
            value={orgDisplayName}
            onChange={(e) => setOrgDisplayName(e.target.value)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
            placeholder="e.g. Acme Corp"
          />
        </section>
      )
    }
    if (step === 2) {
      return (
        <StudioStructureStep
          busy={busy}
          setBusy={setBusy}
          setError={setError}
          selectedNodeId={selectedNodeId}
          onSelectNode={(id) => {
            handleSelectStructureNode(id, '')
          }}
          onCollectionSelect={handleCollectionSelect}
          onStructurePath={setStructureLabel}
          storageProfileLabel={storageProfileLabel}
        />
      )
    }
    if (step === 3) {
      return (
        <section className="space-y-4">
          <h2 className="text-lg font-semibold text-slate-900">{COPY.step2Title}</h2>
          <p className="text-sm text-slate-600">{COPY.step2Hint}</p>
          <div className="space-y-2">
            {storageProfiles.map((profile) => {
              const inputId = `storage-profile-${profile.id}`
              return (
              <label
                key={profile.id}
                htmlFor={inputId}
                className={`flex items-start gap-3 border rounded-xl p-4 cursor-pointer ${
                  storageProfile === profile.id
                    ? 'border-indigo-600 bg-indigo-50 ring-2 ring-indigo-200'
                    : 'border-slate-200'
                }`}
              >
                <input
                  id={inputId}
                  type="radio"
                  name="storage-profile"
                  value={profile.id}
                  checked={storageProfile === profile.id}
                  onChange={() => setStorageProfile(profile.id)}
                  className="mt-1"
                  aria-label={profile.label}
                />
                <span>
                  <span className="font-medium text-slate-900">{profile.label}</span>
                  <span className="block text-sm text-slate-600 mt-0.5">{profile.description}</span>
                </span>
              </label>
            )})}
          </div>
          {projectId && (
            <p className="text-sm text-slate-800 bg-slate-50 border border-slate-200 rounded-lg p-3">
              {COPY.step2Path}:{' '}
              <code className="text-xs">projects/{projectId}/</code>
            </p>
          )}
        </section>
      )
    }
    if (step === 4) {
      if (!projectId) {
        return (
          <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-4">
            Select a collection in the Structure step before uploading files.
          </p>
        )
      }
      return (
        <StudioFilesStep
          projectId={projectId}
          extensions={extensions}
          onToggleExtension={toggleExtension}
          corpusTags={corpusTags}
          onCorpusTagsChange={setCorpusTags}
          enrichMetadata={enrichMetadata}
          onEnrichMetadataChange={setEnrichMetadata}
          canEnrich={canEnrich}
          onPersistManifest={persistFilesManifest}
          onIndexed={() => {
            setIndexed(true)
            setHasFiles(true)
            refreshProject(projectId)
          }}
          onApplyFirst={handleApply}
        />
      )
    }
    if (step === 5) {
      return (
        <section className="space-y-4">
          <h2 className="text-lg font-semibold text-slate-900">{COPY.step4Title}</h2>
          <p className="text-sm text-slate-600">{COPY.step4Hint}</p>
          {warnings.map((w) => (
            <p key={w.stack_id} className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-3">
              {w.message}
            </p>
          ))}
          <div className="grid gap-3 sm:grid-cols-3">
            {stacks.map((stack) => (
              <button
                key={stack.id}
                type="button"
                onClick={() => handleStackChange(stack.id)}
                className={`text-left border rounded-xl p-4 transition-colors ${
                  selectedStack === stack.id
                    ? 'border-indigo-600 bg-indigo-50 ring-2 ring-indigo-200'
                    : 'border-slate-200 hover:border-slate-300'
                }`}
                aria-pressed={selectedStack === stack.id}
              >
                <p className="font-semibold text-slate-900">{stack.label}</p>
                <p className="text-sm text-slate-600 mt-1">{stack.description}</p>
              </button>
            ))}
          </div>
          <p className="text-xs text-slate-500">{COPY.step4Faq}</p>
        </section>
      )
    }
    return (
      <StudioTryConnect
        projectId={projectId}
        scopeNodeId={selectedNodeId}
        status={status}
        corpusTags={corpusTags}
        busy={busy}
        setBusy={setBusy}
        setError={setError}
      />
    )
  }

  return (
    <div>
      <ProjectPicker
        projects={projects}
        projectId={projectId}
        structureLabel={structureLabel}
        onSelect={async (id) => {
          setProjectId(id)
          await refreshProject(id)
        }}
        busy={busy}
      />

      <StatusStrip
        hasFiles={hasFiles || indexed}
        indexed={indexed}
        status={status}
        lastIndexedAt={lastIndexedAt}
        structureLabel={structureLabel}
        hasCollections={hasCollections}
      />

      <nav className="flex gap-2 mb-6 flex-wrap" aria-label="Wizard steps">
        {STEPS.map((s) => (
          <button
            key={s.id}
            type="button"
            onClick={() => setStep(s.id)}
            className={`px-3 py-1.5 text-sm rounded-full ${
              step === s.id ? 'bg-indigo-600 text-white' : 'bg-slate-200 text-slate-700'
            }`}
          >
            {s.id}. {s.label}
          </button>
        ))}
      </nav>

      {issues.length > 0 && (
        <ul className="mb-4 space-y-2">
          {issues.map((issue) => {
            const mapped = mapIssueToUser(issue)
            return (
              <li
                key={`${issue.code}-${issue.message}`}
                className={`text-sm rounded-lg p-3 ${
                  issue.severity === 'block'
                    ? 'bg-red-50 text-red-900 border border-red-200'
                    : 'bg-amber-50 text-amber-900 border border-amber-200'
                }`}
              >
                <strong>{mapped.title}</strong> — {mapped.body}
              </li>
            )
          })}
        </ul>
      )}

      {error && (
        <p className="mb-4 text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" role="alert">
          {error}
        </p>
      )}

      {renderStep()}

      <ItManifestPanel projectId={projectId} />

      <footer className="mt-8 flex flex-wrap gap-3">
        {step > 1 && (
          <button
            type="button"
            onClick={() => setStep((s) => Math.max(1, s - 1))}
            className="px-4 py-2 text-sm border border-slate-300 rounded-lg text-slate-700"
          >
            Back
          </button>
        )}
        {step < 6 && (
          <button
            type="button"
            disabled={busy}
            onClick={async () => {
              setError('')
              setBusy(true)
              try {
                if (step === 1) await handleSaveOrganization()
                if (step === 3) {
                  await patchOrganization({ storage_profile: storageProfile })
                }
                if (step === 4 && projectId) await persistFilesManifest()
                setStep((s) => Math.min(6, s + 1))
              } catch (e) {
                setError(e.message)
              } finally {
                setBusy(false)
              }
            }}
            className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-lg hover:bg-indigo-700 disabled:opacity-50"
          >
            Continue
          </button>
        )}
        {projectId && (
          <button
            type="button"
            disabled={busy}
            onClick={handleApply}
            className="px-4 py-2 bg-slate-800 text-white text-sm font-medium rounded-lg hover:bg-slate-900 disabled:opacity-50"
          >
            {status === 'rebuild_required' ? COPY.rebuildCta : COPY.applyCta}
          </button>
        )}
      </footer>
    </div>
  )
}

RagStudio.propTypes = {
  initialStep: PropTypes.number,
}
