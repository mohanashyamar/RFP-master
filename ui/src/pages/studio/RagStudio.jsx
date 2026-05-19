import { useCallback, useEffect, useState } from 'react'
import { StatusStrip } from './StatusStrip'
import { ProjectPicker } from './ProjectPicker'
import { StudioFilesStep } from './StudioFilesStep'
import { StudioTryConnect } from './StudioTryConnect'
import { ItManifestPanel } from './ItManifestPanel'
import { COPY, CORPUS_TAG_FIELDS, FILE_GROUPS, STEPS } from '../../studio/copy'
import { mapIssueToUser } from '../../studio/messages'
import {
  applyProject,
  createProject,
  duplicateProject,
  fetchCapabilities,
  fetchStacks,
  getProject,
  listProjects,
  setStack,
  updateProject,
} from '../../studio/api'

const slugify = (name) =>
  name
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 64)

const emptyCorpusTags = () =>
  Object.fromEntries(CORPUS_TAG_FIELDS.map(({ key }) => [key, '']))

export default function RagStudio() {
  const [step, setStep] = useState(1)
  const [stacks, setStacks] = useState([])
  const [projects, setProjects] = useState([])
  const [warnings, setWarnings] = useState([])
  const [projectId, setProjectId] = useState('')
  const [displayName, setDisplayName] = useState('')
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

  const refreshProjectList = useCallback(async () => {
    const data = await listProjects()
    setProjects(data.projects || [])
  }, [])

  const refreshProject = useCallback(async (id) => {
    if (!id) return
    const data = await getProject(id)
    setStatus(data.status || 'ready')
    setIssues(data.issues || [])
    setIndexed(Boolean(data.project?.index_fingerprint?.ingested_at))
    setLastIndexedAt(data.project?.index_fingerprint?.ingested_at || '')
    setSelectedStack(data.project?.search_stack || 'balanced')
    const exts = data.project?.corpus?.allowed_extensions
    if (exts?.length) setExtensions(exts)
    const tags = data.project?.corpus?.tags || {}
    setCorpusTags({
      ...emptyCorpusTags(),
      ...Object.fromEntries(
        CORPUS_TAG_FIELDS.map(({ key }) => [key, String(tags[key] || '')]),
      ),
    })
    setEnrichMetadata(Boolean(data.project?.ingest?.enrich_metadata))
    setPdfTableMode(data.project?.ingest?.pdf_table_mode || 'auto')
  }, [])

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
    refreshProjectList().then(() => {
      return listProjects()
    }).then((data) => {
      const first = data.projects?.[0]
      if (first?.project_id) {
        setProjectId(first.project_id)
        setDisplayName(first.display_name || first.project_id)
        refreshProject(first.project_id)
      }
    }).catch(() => {})
  }, [refreshProject, refreshProjectList])

  const handleCreate = async () => {
    setError('')
    setBusy(true)
    try {
      const id = slugify(displayName || projectId)
      if (!id) throw new Error('Enter a knowledge base name.')
      await createProject({
        project_id: id,
        display_name: displayName || id,
        search_stack: selectedStack,
      })
      await updateProject(id, { corpus: { allowed_extensions: extensions } })
      await applyProject(id)
      setProjectId(id)
      await refreshProjectList()
      await refreshProject(id)
      setStep(2)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSelectProject = async (id) => {
    setProjectId(id)
    const p = projects.find((x) => x.project_id === id)
    setDisplayName(p?.display_name || id)
    await refreshProject(id)
  }

  const handleDuplicate = async () => {
    if (!projectId) return
    const newId = `${projectId}-copy`.slice(0, 64)
    setBusy(true)
    try {
      await duplicateProject(projectId, {
        new_project_id: newId,
        display_name: `${displayName} (copy)`,
      })
      await refreshProjectList()
      setProjectId(newId)
      await refreshProject(newId)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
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
          <label className="block text-sm font-medium text-slate-700" htmlFor="kb-name">
            Knowledge base name
          </label>
          <input
            id="kb-name"
            type="text"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
            placeholder="e.g. Proposal library"
          />
        </section>
      )
    }
    if (step === 2) {
      return (
        <section className="space-y-4">
          <h2 className="text-lg font-semibold text-slate-900">{COPY.step2Title}</h2>
          <p className="text-sm text-slate-600">{COPY.step2Hint}</p>
          <p className="text-sm text-slate-800 bg-slate-50 border border-slate-200 rounded-lg p-3">
            {COPY.step2Path}: <code className="text-xs">projects/{projectId || '…'}/vector_db</code>
          </p>
        </section>
      )
    }
    if (step === 3) {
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
    if (step === 4) {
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
        onSelect={handleSelectProject}
        onDuplicate={handleDuplicate}
        busy={busy}
      />

      <StatusStrip
        hasFiles={hasFiles || indexed}
        indexed={indexed}
        status={status}
        lastIndexedAt={lastIndexedAt}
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
        {step < 5 && (
          <button
            type="button"
            disabled={busy}
            onClick={async () => {
              if (step === 1 && !projectId) {
                await handleCreate()
                return
              }
              if (step === 3 && projectId) {
                await persistFilesManifest()
              }
              setStep((s) => Math.min(5, s + 1))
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
