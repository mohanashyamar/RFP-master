import { useEffect, useState } from 'react'
import { Button } from '../../../components/ui/button'
import { TemplatePickerPanel } from '../../../components/TemplatePickerPanel'
import {
  generatePreview,
  getLibraryPrompts,
  listBuilderModels,
  listCredentials,
  saveLibraryPrompts,
} from '../../../studio/builder-api'

const DEFAULT_USER_TEMPLATE = '{{context}}\n\nQuestion: {{question}}'

const DEFAULT_SYSTEM =
  'You are an expert assistant. Use ONLY the provided reference materials. Do not invent facts. Answer clearly and concisely.'

export const GeneratorPanel = ({ projectId, blocks, setDesign }) => {
  const gen = blocks?.generator || {}
  const prompts = gen.prompts || {}
  const [chatModels, setChatModels] = useState([])
  const [credentials, setCredentials] = useState([])
  const [testQuestion, setTestQuestion] = useState('')
  const [preview, setPreview] = useState(null)
  const [previewBusy, setPreviewBusy] = useState(false)
  const [previewError, setPreviewError] = useState('')
  const [templatePickerOpen, setTemplatePickerOpen] = useState(false)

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
    listBuilderModels('chat')
      .then((r) => setChatModels(r.models || []))
      .catch(() => {})
    listCredentials()
      .then((r) => setCredentials(r.credentials || []))
      .catch(() => {})
    if (projectId) {
      getLibraryPrompts(projectId)
        .then((r) => {
          const p = r.prompts || {}
          if (p.answer_system || p.user_template) {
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
                },
              },
            }))
          }
        })
        .catch(() => {})
    }
  }, [projectId, setDesign])

  const handleSavePrompts = async () => {
    if (!projectId) return
    await saveLibraryPrompts(projectId, {
      answer_system: prompts.answer_system || DEFAULT_SYSTEM,
      user_template: prompts.user_template || DEFAULT_USER_TEMPLATE,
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

  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={Boolean(gen.enabled)}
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
        Enable answer generation
      </label>
      <label className="block">
        Credential
        <select
          className="mt-1 w-full border rounded px-2 py-1"
          value={gen.credential_ref || ''}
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
        Model
        <select
          className="mt-1 w-full border rounded px-2 py-1"
          value={gen.model || ''}
          onChange={(e) => updateGenerator({ model: e.target.value })}
        >
          <option value="">Inherit from settings</option>
          {chatModels.map((m) => (
            <option key={m.id} value={m.id}>
              {m.label}
            </option>
          ))}
        </select>
      </label>
      <label className="block">
        Temperature ({gen.temperature ?? 0.2})
        <input
          type="range"
          min="0"
          max="1"
          step="0.05"
          className="mt-1 w-full"
          value={gen.temperature ?? 0.2}
          onChange={(e) => updateGenerator({ temperature: Number(e.target.value) })}
        />
      </label>
      <label className="block">
        Max output tokens
        <input
          type="number"
          className="mt-1 w-full border rounded px-2 py-1"
          value={gen.max_output_tokens ?? 4096}
          onChange={(e) => updateGenerator({ max_output_tokens: Number(e.target.value) })}
        />
      </label>
      <label className="block">
        Context profile
        <select
          className="mt-1 w-full border rounded px-2 py-1"
          value={gen.context_profile || 'rfp'}
          onChange={(e) => updateGenerator({ context_profile: e.target.value })}
        >
          <option value="rfp">RFP (default)</option>
          <option value="default">Generic</option>
        </select>
      </label>
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium text-slate-700">Prompts</span>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setTemplatePickerOpen(true)}
        >
          Select template
        </Button>
      </div>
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
        System prompt
        <textarea
          rows={5}
          className="mt-1 w-full border rounded px-2 py-1 font-mono text-xs"
          value={prompts.answer_system || ''}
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
        User message template
        <textarea
          rows={3}
          className="mt-1 w-full border rounded px-2 py-1 font-mono text-xs"
          value={prompts.user_template || DEFAULT_USER_TEMPLATE}
          onChange={(e) => updatePrompts({ user_template: e.target.value })}
        />
      </label>
      <button type="button" className="px-2 py-1 text-xs border rounded" onClick={handleSavePrompts}>
        Save prompts
      </button>
      <label className="block pt-2 border-t">
        Test question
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
        <div className="text-xs space-y-2 bg-slate-50 p-2 rounded border" role="region" aria-label="Preview answer">
          <p className="font-medium text-slate-800">Answer</p>
          <p className="whitespace-pre-wrap">{preview.answer}</p>
          {preview.latency_ms && (
            <p className="text-slate-500">
              Retrieval {Math.round(preview.latency_ms.retrieval)} ms · Generation{' '}
              {Math.round(preview.latency_ms.generation)} ms
            </p>
          )}
        </div>
      )}
    </div>
  )
}
