import PropTypes from 'prop-types'
import { useEffect, useState } from 'react'
import { Button } from '../../../components/ui/button'
import { TemplatePickerPanel } from '../../../components/TemplatePickerPanel'
import {
  assignPromptTemplate,
  generatePreview,
  getLibraryPrompts,
  listCredentials,
  saveLibraryPrompts,
} from '../../../studio/builder-api'
import { listModelsForRole, formatModelDropdownLabel } from '../../../studio/model-catalog-api'
import { useOrg } from '../../../context/OrgContext'
import { useOrgRole } from '../../../hooks/useOrgRole'
import { savePromptTemplate } from '../../../studio/templates-api'
import { slugFromLabel, validateTemplateId } from '../../../lib/template-form'
import { readTemplateDragId } from '../../../lib/product-storage-keys.js'
import { GeneratorBehaviorProfileSection } from './GeneratorBehaviorProfileSection'
import {
  generatorOnPipelinePath,
  resolveGenerationEnabled,
} from '../pipeline/pipeline-generation'

const DEFAULT_CONTEXT_PROFILE = 'default'

const DEFAULT_USER_TEMPLATE = '{{context}}\n\nQuestion: {{question}}'

const DEFAULT_SYSTEM =
  'You are a helpful assistant. Use ONLY the provided reference materials.\n' +
  'Do not invent facts. If the materials do not support an answer, say so briefly.\n' +
  'Write clear, concise prose in 2–4 short paragraphs unless the user asks for a list.'

export const GeneratorPanel = ({ projectId, blocks, setDesign, design, hideContextProfile = false }) => {
  const { activeOrgId } = useOrg()
  const { isOrgAdmin, canManageStructure } = useOrgRole(activeOrgId)
  const gen = blocks?.generator || {}
  const prompts = gen.prompts || {}
  const onPath = design ? generatorOnPipelinePath(design) : true
  const intentEnabled = Boolean(gen.enabled)
  const generationActive = design ? resolveGenerationEnabled(design) : intentEnabled
  const [chatModels, setChatModels] = useState([])
  const [credentials, setCredentials] = useState([])
  const [testQuestion, setTestQuestion] = useState('')
  const [preview, setPreview] = useState(null)
  const [previewBusy, setPreviewBusy] = useState(false)
  const [previewError, setPreviewError] = useState('')
  const [templatePickerOpen, setTemplatePickerOpen] = useState(false)
  const [saveDialogOpen, setSaveDialogOpen] = useState(false)
  const [templateLabel, setTemplateLabel] = useState('')
  const [templateId, setTemplateId] = useState('')
  const [saveTemplateBusy, setSaveTemplateBusy] = useState(false)
  const [templateMessage, setTemplateMessage] = useState('')
  const [templateError, setTemplateError] = useState('')
  const [hasPromptOverrideFiles, setHasPromptOverrideFiles] = useState(false)

  const updateGenerator = (patch) => {
    setDesign((d) => ({
      ...d,
      blocks: {
        ...d.blocks,
        generator: { ...d.blocks.generator, ...patch },
      },
    }))
  }

  const updatePrompts = (patch) => {
    updateGenerator({
      prompts: { ...prompts, ...patch },
    })
  }

  useEffect(() => {
    listModelsForRole('chat', { orgId: activeOrgId })
      .then((r) => setChatModels(r.models || []))
      .catch(() => {})
    if (isOrgAdmin) {
      listCredentials()
        .then((r) => setCredentials(r.credentials || []))
        .catch(() => {})
    }
    if (projectId) {
      getLibraryPrompts(projectId)
        .then((r) => {
          const p = r.prompts || {}
          setHasPromptOverrideFiles(Boolean(p.has_prompt_override_files))
          if (p.answer_system || p.user_template || p.behavior_profile_id || p.mcp_instructions) {
            setDesign((d) => ({
              ...d,
              blocks: {
                ...d.blocks,
                generator: {
                  ...d.blocks.generator,
                  prompts: {
                    answer_system: p.answer_system || d.blocks?.generator?.prompts?.answer_system,
                    user_template: p.user_template || d.blocks?.generator?.prompts?.user_template,
                  },
                  mcp_instructions: p.mcp_instructions || d.blocks?.generator?.mcp_instructions || '',
                  behavior_profile_id:
                    p.behavior_profile_id || d.blocks?.generator?.behavior_profile_id || '',
                },
              },
            }))
          }
        })
        .catch(() => {})
    }
  }, [projectId, setDesign, activeOrgId, isOrgAdmin])

  const handleSavePrompts = async () => {
    if (!projectId || !canManageStructure) return
    await saveLibraryPrompts(projectId, {
      answer_system: prompts.answer_system || DEFAULT_SYSTEM,
      user_template: prompts.user_template || DEFAULT_USER_TEMPLATE,
      mcp_instructions: gen.mcp_instructions || '',
      behavior_profile_id: gen.behavior_profile_id || '',
    })
  }

  const handleTest = async () => {
    if (!projectId || !testQuestion.trim()) return
    setPreviewBusy(true)
    setPreviewError('')
    try {
      await handleSavePrompts()
      const res = await generatePreview(projectId, testQuestion.trim())
      setPreview(res)
    } catch (e) {
      setPreviewError(e.message)
      setPreview(null)
    } finally {
      setPreviewBusy(false)
    }
  }

  const handleDropTemplate = async (templateIdValue) => {
    if (!canManageStructure || !projectId || !templateIdValue) return
    setTemplateError('')
    setTemplateMessage('')
    try {
      const assigned = await assignPromptTemplate(projectId, templateIdValue)
      updateGenerator({
        template_id: assigned.template_id,
        prompts: {
          ...prompts,
          answer_system: assigned.answer_system || prompts.answer_system,
          user_template: assigned.user_template || prompts.user_template,
        },
      })
      setTemplateMessage(`Template assigned: ${assigned.template_label || assigned.template_id}`)
    } catch (e) {
      setTemplateError(e.message)
    }
  }

  const handleSaveAsTemplate = async () => {
    const cleanLabel = templateLabel.trim()
    const resolvedId = (templateId || slugFromLabel(cleanLabel)).trim()
    const idError = validateTemplateId(resolvedId)
    if (!cleanLabel || idError) {
      setTemplateError(idError || 'Template label is required.')
      return
    }
    setSaveTemplateBusy(true)
    setTemplateError('')
    try {
      await savePromptTemplate({
        id: resolvedId,
        label: cleanLabel,
        domain: 'general',
        answer_system: prompts.answer_system || DEFAULT_SYSTEM,
        user_template: prompts.user_template || DEFAULT_USER_TEMPLATE,
        mcp_instructions: gen.mcp_instructions || '',
      })
      setTemplateMessage(`Template saved: ${resolvedId}`)
      setSaveDialogOpen(false)
      setTemplateLabel('')
      setTemplateId('')
    } catch (e) {
      setTemplateError(e.message)
    } finally {
      setSaveTemplateBusy(false)
    }
  }

  const generationStatusMessage = resolveGenerationStatusMessage(generationActive, onPath)

  return (
    <div className="space-y-3">
      <output
        className={`text-xs rounded-lg px-3 py-2 border block ${
          generationActive
            ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
            : 'bg-slate-50 border-slate-200 text-slate-700'
        }`}
      >
        {generationStatusMessage}
      </output>
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={intentEnabled}
          disabled={!onPath || !canManageStructure}
          title={
            onPath
              ? undefined
              : 'Connect the Generator block on the pipeline canvas first'
          }
          onChange={(e) => {
            const enabled = e.target.checked
            const patch = { enabled }
            if (enabled && !prompts.answer_system) {
              patch.prompts = {
                ...prompts,
                answer_system: DEFAULT_SYSTEM,
                user_template: prompts.user_template || DEFAULT_USER_TEMPLATE,
              }
            }
            updateGenerator(patch)
          }}
        />
        <span>Enable answer generation</span>
      </label>
      <label className="block">
        <span className="block">Credential</span>
        <select
          className="mt-1 w-full border rounded px-2 py-1"
          value={gen.credential_ref || ''}
          disabled={!canManageStructure}
          onChange={(e) => updateGenerator({ credential_ref: e.target.value || null })}
        >
          <option value="">Use workspace LLM settings</option>
          {credentials.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label} ({c.provider})
            </option>
          ))}
        </select>
      </label>
      <label className="block">
        <span className="block">Model</span>
        {!chatModels.length && (
          <p className="mt-1 text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded px-2 py-1.5">
            No chat models are currently available. Contact your administrator.
          </p>
        )}
        {chatModels.some((m) => m.id === gen.model && m.needs_connection) && (
          <p className="mt-1 text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded px-2 py-1.5">
            Selected model requires an organization API key. Connect it under Platform → Organization defaults → Cloud inference models.
          </p>
        )}
        <select
          className="mt-1 w-full border rounded px-2 py-1"
          value={gen.model || ''}
          disabled={!canManageStructure}
          onChange={(e) => updateGenerator({ model: e.target.value })}
        >
          <option value="">Inherit from settings</option>
          {chatModels.map((m) => (
            <option key={m.id} value={m.id}>
              {formatModelDropdownLabel(m)}
            </option>
          ))}
        </select>
      </label>
      <label className="block">
        <span className="block">Temperature ({gen.temperature ?? 0.2})</span>
        <input
          type="range"
          min="0"
          max="1"
          step="0.05"
          className="mt-1 w-full"
          value={gen.temperature ?? 0.2}
          disabled={!canManageStructure}
          onChange={(e) => updateGenerator({ temperature: Number(e.target.value) })}
        />
      </label>
      <label className="block">
        <span className="block">Max output tokens</span>
        <input
          type="number"
          className="mt-1 w-full border rounded px-2 py-1"
          value={gen.max_output_tokens ?? 4096}
          disabled={!canManageStructure}
          onChange={(e) => updateGenerator({ max_output_tokens: Number(e.target.value) })}
        />
      </label>
      {!hideContextProfile && (
        <label className="block">
          <span className="block">Context profile</span>
          <select
            className="mt-1 w-full border rounded px-2 py-1"
            value={gen.context_profile || DEFAULT_CONTEXT_PROFILE}
            disabled={!canManageStructure}
            onChange={(e) => updateGenerator({ context_profile: e.target.value })}
          >
            <option value="default">Generic (default)</option>
            <option value="proposals">Proposals / questionnaires (example)</option>
          </select>
          <p className="text-xs text-slate-500 mt-1">
            Shapes how retrieved chunks are grouped in the prompt. Use proposals for RFP/Q&A documents
            with question anchors.
          </p>
        </label>
      )}
      <GeneratorBehaviorProfileSection
        projectId={projectId}
        behaviorProfileId={gen.behavior_profile_id || ''}
        hasPromptOverrideFiles={hasPromptOverrideFiles}
        readOnly={!canManageStructure}
        onLinked={(profileId) => updateGenerator({ behavior_profile_id: profileId })}
        onOverridesCleared={() => {
          setHasPromptOverrideFiles(false)
          updatePrompts({ answer_system: '', user_template: DEFAULT_USER_TEMPLATE })
        }}
      />
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium text-slate-700">Prompts</span>
        {canManageStructure ? (
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setTemplatePickerOpen(true)}
          >
            Select template
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setSaveDialogOpen(true)
              if (!templateId) setTemplateId(slugFromLabel(templateLabel || 'template'))
            }}
          >
            Save as template
          </Button>
        </div>
        ) : null}
      </div>
      {canManageStructure ? (
      <button
        type="button"
        className="w-full text-left rounded-lg border border-dashed border-slate-300 bg-slate-50 p-3 text-xs text-slate-600"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault()
          handleDropTemplate(readTemplateDragId(event.dataTransfer).trim())
        }}
        onClick={() => setTemplatePickerOpen(true)}
      >
        Drop a template here to assign it to this library generator, or click to browse templates.
      </button>
      ) : null}
      {canManageStructure ? (
      <a href="#/settings/templates" className="inline-block text-xs text-indigo-600 hover:underline">
        Manage templates
      </a>
      ) : null}
      <TemplatePickerPanel
        open={templatePickerOpen}
        onClose={() => setTemplatePickerOpen(false)}
        onSelect={(template) => {
          updatePrompts({
            answer_system: template.answer_system,
            user_template: template.user_template,
          })
        }}
      />
      <label className="block">
        <span className="block">System prompt</span>
        <textarea
          rows={5}
          className="mt-1 w-full border rounded px-2 py-1 font-mono text-xs"
          value={prompts.answer_system || ''}
          disabled={!canManageStructure}
          onChange={(e) => updatePrompts({ answer_system: e.target.value })}
          placeholder={DEFAULT_SYSTEM}
        />
      </label>
      <p className="text-xs text-slate-500">
        Variables:{' '}
        <code className="bg-slate-100 px-1 rounded">{'{{question}}'}</code>,{' '}
        <code className="bg-slate-100 px-1 rounded">{'{{context}}'}</code>
      </p>
      <label className="block">
        <span className="block">User message template</span>
        <textarea
          rows={3}
          className="mt-1 w-full border rounded px-2 py-1 font-mono text-xs"
          value={prompts.user_template || DEFAULT_USER_TEMPLATE}
          disabled={!canManageStructure}
          onChange={(e) => updatePrompts({ user_template: e.target.value })}
        />
      </label>
      <label className="block">
        <span className="block">AI Assistant Instructions (Cursor / Claude Desktop)</span>
        <textarea
          rows={3}
          className="mt-1 w-full border rounded px-2 py-1 text-xs"
          value={gen.mcp_instructions || ''}
          disabled={!canManageStructure}
          onChange={(e) => updateGenerator({ mcp_instructions: e.target.value })}
          placeholder="Instructions sent when your team searches the knowledge base from Cursor or Claude Desktop."
        />
      </label>
      <p className="text-xs text-slate-500">
        Prompts are saved with Save on the pipeline toolbar above.
      </p>
      {(templateMessage || templateError) && (
        <p className={`text-xs rounded p-2 ${templateError ? 'bg-red-50 text-red-700' : 'bg-emerald-50 text-emerald-700'}`}>
          {templateError || templateMessage}
        </p>
      )}
      <label className="block pt-2 border-t">
        <span className="block">Test question</span>
        <input
          type="text"
          className="mt-1 w-full border rounded px-2 py-1"
          value={testQuestion}
          onChange={(e) => setTestQuestion(e.target.value)}
          placeholder="Ask a question against the indexed library…"
        />
      </label>
      <button
        type="button"
        disabled={previewBusy || !testQuestion.trim()}
        onClick={handleTest}
        className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg disabled:opacity-50"
      >
        {previewBusy ? 'Testing…' : 'Test prompt'}
      </button>
      {previewError && (
        <p className="text-xs text-red-700 bg-red-50 p-2 rounded">{previewError}</p>
      )}
      {preview && (
        <section aria-label="Preview answer" className="text-xs space-y-2 bg-slate-50 p-2 rounded border">
          <p className="font-medium text-slate-800">Answer</p>
          <p className="whitespace-pre-wrap">{preview.answer}</p>
          {preview.latency_ms && (
            <p className="text-slate-500">
              Retrieval {Math.round(preview.latency_ms.retrieval)} ms · Generation{' '}
              {Math.round(preview.latency_ms.generation)} ms
            </p>
          )}
        </section>
      )}
      {saveDialogOpen && (
        <dialog open className="rounded-xl border border-slate-200 p-0 shadow-lg">
          <div className="p-4 space-y-3 w-[22rem] max-w-full">
            <h3 className="text-sm font-semibold text-slate-900">Save prompt template</h3>
            <label className="block text-sm">
              <span className="block">Label</span>
              <input
                type="text"
                value={templateLabel}
                onChange={(e) => {
                  const label = e.target.value
                  setTemplateLabel(label)
                  if (!templateId) setTemplateId(slugFromLabel(label || 'template'))
                }}
                className="mt-1 w-full border rounded px-2 py-1"
              />
            </label>
            <label className="block text-sm">
              <span className="block">Template id</span>
              <input
                type="text"
                value={templateId}
                onChange={(e) => setTemplateId(e.target.value)}
                className="mt-1 w-full border rounded px-2 py-1"
              />
            </label>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="px-2 py-1 text-xs border rounded"
                onClick={() => setSaveDialogOpen(false)}
                disabled={saveTemplateBusy}
              >
                Cancel
              </button>
              <button
                type="button"
                className="px-2 py-1 text-xs bg-indigo-600 text-white rounded disabled:opacity-50"
                onClick={handleSaveAsTemplate}
                disabled={saveTemplateBusy}
              >
                {saveTemplateBusy ? 'Saving…' : 'Save'}
              </button>
            </div>
          </div>
        </dialog>
      )}
    </div>
  )
}

const resolveGenerationStatusMessage = (isActive, isOnPath) => {
  if (isActive) {
    return 'Generation is active — wired on canvas and enabled below.'
  }
  if (isOnPath) {
    return 'Generation is off — enable below to synthesize answers after search.'
  }
  return 'Wire Search → Generator → Connect on the canvas, then enable generation.'
}

const generatorPromptsPropType = PropTypes.shape({
  answer_system: PropTypes.string,
  user_template: PropTypes.string,
})

const generatorBlockPropType = PropTypes.shape({
  enabled: PropTypes.bool,
  credential_ref: PropTypes.string,
  model: PropTypes.string,
  temperature: PropTypes.number,
  max_output_tokens: PropTypes.number,
  context_profile: PropTypes.string,
  template_id: PropTypes.string,
  behavior_profile_id: PropTypes.string,
  prompts: generatorPromptsPropType,
})

const blocksPropType = PropTypes.shape({
  generator: generatorBlockPropType,
})

GeneratorPanel.propTypes = {
  projectId: PropTypes.string,
  blocks: blocksPropType,
  setDesign: PropTypes.func.isRequired,
  design: PropTypes.object,
  hideContextProfile: PropTypes.bool,
}
