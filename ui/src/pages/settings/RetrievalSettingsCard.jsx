import { useState, useEffect } from 'react'
import PropTypes from 'prop-types'
import { Label, Input, Select } from './settings-ui'
import {
  TUNING_PRESET_OPTIONS,
  applyTuningPreset,
  TUNING_BALANCED,
  TUNING_STRICT,
} from './retrieval-tuning-presets'

function presetMatchesCfg(cfg, preset) {
  return Object.entries(preset.updates).every(
    ([key, value]) => String(cfg[key] ?? '') === value,
  )
}

function SectionToggle({ title, subtitle, open, onToggle, children }) {
  return (
    <div className="border border-slate-100 rounded-lg overflow-hidden">
      <button
        type="button"
        onClick={onToggle}
        className="w-full flex items-center justify-between px-4 py-3 text-left bg-slate-50/80 hover:bg-slate-50"
        aria-expanded={open}
      >
        <div>
          <span className="text-xs font-semibold text-slate-800">{title}</span>
          {subtitle && <span className="text-xs text-slate-400 ml-2">{subtitle}</span>}
        </div>
        <svg className={`w-4 h-4 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`}
          fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
          <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
        </svg>
      </button>
      {open && <div className="px-4 pb-4 pt-3 border-t border-slate-100">{children}</div>}
    </div>
  )
}

const tuningPresetToneClass = (presetId) => {
  if (presetId === TUNING_BALANCED) return 'bg-indigo-600 text-white hover:bg-indigo-700'
  if (presetId === TUNING_STRICT) return 'bg-slate-100 text-slate-900 hover:bg-slate-200'
  return 'bg-amber-50 text-amber-950 hover:bg-amber-100'
}

function TuningPresetButton({ preset, selected, onClick }) {
  const tone = tuningPresetToneClass(preset.id)
  const ring = selected ? 'ring-2 ring-indigo-500 ring-offset-1' : ''
  return (
    <button
      type="button"
      onClick={onClick}
      className={`px-3 py-2 text-xs font-medium rounded-lg flex flex-col items-start text-left max-w-xs ${tone} ${ring}`}
    >
      <span className="font-semibold">{preset.label}</span>
      <span className="text-[11px] font-normal opacity-90 leading-snug mt-0.5">{preset.description}</span>
    </button>
  )
}

export function RetrievalSettingsCard({ cfg, setCfg, set, defaultExpanded = false, hideIngestFields = false }) {
  const [cardOpen, setCardOpen] = useState(defaultExpanded)
  const [breadthOpen, setBreadthOpen] = useState(false)
  const [expertOpen, setExpertOpen] = useState(false)

  useEffect(() => {
    if (defaultExpanded) setCardOpen(true)
  }, [defaultExpanded])

  return (
    <div className="bg-white border border-slate-200 rounded-xl">
      <button
        type="button"
        onClick={() => setCardOpen(v => !v)}
        className="w-full flex items-center justify-between px-6 py-4 text-left"
        aria-expanded={cardOpen}
      >
        <div>
          <span className="text-sm font-semibold text-slate-900">Retrieval Settings</span>
          <span className="text-xs text-slate-400 ml-2">
            Fine-tune search results and confidence
          </span>
        </div>
        <svg className={`w-4 h-4 text-slate-400 transition-transform ${cardOpen ? 'rotate-180' : ''}`}
          fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
          <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
        </svg>
      </button>
      {cardOpen && (
        <div className="px-6 pb-6 border-t border-slate-100 pt-4 space-y-4">
          <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 leading-relaxed">
            All changes apply on your next search after Save — no API restart needed.
            Chunk size changes take effect on your next ingest.
          </p>
          <div className="space-y-2">
            <p className="text-xs font-semibold text-slate-800">Quick tuning presets</p>
            <p className="text-xs text-slate-500">Pick a style, then Save Settings and try Search again.</p>
            <div className="flex flex-wrap gap-2">
              {TUNING_PRESET_OPTIONS.map(preset => (
                <TuningPresetButton
                  key={preset.id}
                  preset={preset}
                  selected={presetMatchesCfg(cfg, preset)}
                  onClick={() => setCfg(prev => applyTuningPreset(prev, preset.id))}
                />
              ))}
            </div>
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <Label hint="Minimum relevance score to return results (0.05–0.99)">
                Confidence threshold
              </Label>
              <Input
                type="number"
                value={cfg.RETRIEVAL_CONFIDENCE_THRESHOLD}
                onChange={v => set('RETRIEVAL_CONFIDENCE_THRESHOLD', v)}
                step="0.05"
                min="0.05"
                max="0.99"
              />
              <p className="text-[11px] text-slate-500 mt-1">
                If Search says no match but snippets look good, try Permissive or lower this number.
              </p>
            </div>
          </div>
          <SectionToggle
            title="Search breadth"
            subtitle="optional"
            open={breadthOpen}
            onToggle={() => setBreadthOpen(v => !v)}
          >
            <div className="grid grid-cols-2 gap-4">
              <div>
                <Label hint="How many chunks each search pass collects">Vector fetch</Label>
                <Input
                  type="number"
                  value={cfg.VECTOR_FETCH_PER_QUERY}
                  onChange={v => set('VECTOR_FETCH_PER_QUERY', v)}
                  min="1"
                />
              </div>
              <div>
                <Label hint="Multiplies max results — larger pool before reranking">Rerank pool multiplier</Label>
                <Input
                  type="number"
                  value={cfg.RERANK_POOL_MULTIPLIER}
                  onChange={v => set('RERANK_POOL_MULTIPLIER', v)}
                  min="1"
                />
              </div>
              <div className="col-span-2">
                <Label hint="smart = local synonyms and short/long handling (recommended)">Query variant mode</Label>
                <Select
                  value={cfg.QUERY_VARIANT_MODE || 'smart'}
                  onChange={v => set('QUERY_VARIANT_MODE', v)}
                  options={[
                    { value: 'smart', label: 'smart — recommended (local synonyms)' },
                    { value: 'minimal', label: 'minimal — exact query only' },
                    { value: 'full', label: 'full — legacy templates' },
                  ]}
                />
                <p className="text-[11px] text-slate-500 mt-1">
                  Smart adds local paraphrase-style variants for short queries and focus phrases for long ones. No online APIs.
                </p>
              </div>
            </div>
          </SectionToggle>
          <SectionToggle
            title="Expert"
            subtitle="RRF, rescue, ingest, debug"
            open={expertOpen}
            onToggle={() => setExpertOpen(v => !v)}
          >
            <div className="grid grid-cols-3 gap-4">
              <div>
                <Label hint="Fusion constant for merging rank lists">RRF K</Label>
                <Input type="number" value={cfg.RRF_K} onChange={v => set('RRF_K', v)} min="1" />
              </div>
              <div>
                <Label hint="Weight for vector similarity ranks">RRF dense weight</Label>
                <Input type="number" value={cfg.RRF_WEIGHT_DENSE} onChange={v => set('RRF_WEIGHT_DENSE', v)} step="0.1" min="0" />
              </div>
              <div>
                <Label hint="Weight for keyword (BM25) ranks">RRF sparse weight</Label>
                <Input type="number" value={cfg.RRF_WEIGHT_SPARSE} onChange={v => set('RRF_WEIGHT_SPARSE', v)} step="0.1" min="0" />
              </div>
              <div>
                <Label hint="Second search if first pass finds nothing">Rescue mode</Label>
                <Select
                  value={cfg.RESCUE_MODE || 'auto'}
                  onChange={v => set('RESCUE_MODE', v)}
                  options={[
                    { value: 'auto', label: 'auto — adaptive' },
                    { value: 'on', label: 'on' },
                    { value: 'off', label: 'off' },
                  ]}
                />
              </div>
              <div>
                <Label hint="How many extra results during rescue">Rescue pool multiplier</Label>
                <Input type="number" value={cfg.RETRIEVAL_RESCUE_TOPN_MULTIPLIER} onChange={v => set('RETRIEVAL_RESCUE_TOPN_MULTIPLIER', v)} min="1" />
              </div>
              <div>
                <Label hint="Query variants used during rescue">Rescue variant mode</Label>
                <Select value={cfg.RETRIEVAL_RESCUE_VARIANT_MODE} onChange={v => set('RETRIEVAL_RESCUE_VARIANT_MODE', v)} options={['full', 'minimal']} />
              </div>
              <div>
                <Label hint="Log candidates when search returns no match">No-match forensics</Label>
                <Select
                  value={cfg.NO_MATCH_FORENSICS_MODE || 'auto'}
                  onChange={v => set('NO_MATCH_FORENSICS_MODE', v)}
                  options={[
                    { value: 'auto', label: 'auto — adaptive' },
                    { value: 'on', label: 'on' },
                    { value: 'off', label: 'off' },
                  ]}
                />
              </div>
              <div>
                <Label hint="How many lines in no-match logs">No-match log top K</Label>
                <Input type="number" value={cfg.RETRIEVAL_LOG_NO_MATCH_TOP_K} onChange={v => set('RETRIEVAL_LOG_NO_MATCH_TOP_K', v)} min="1" max="15" />
              </div>
              <div>
                <Label hint="Characters per snippet in logs">No-match snippet length</Label>
                <Input type="number" value={cfg.RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS} onChange={v => set('RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS', v)} min="40" max="2000" />
              </div>
              {!hideIngestFields && (
                <>
              <div>
                <Label hint="Tokens per chunk — re-ingest required">Chunk size</Label>
                <Input type="number" value={cfg.INGEST_CHUNK_SIZE_TOKENS} onChange={v => set('INGEST_CHUNK_SIZE_TOKENS', v)} min="16" max="32768" />
              </div>
              <div>
                <Label hint="Overlap between chunks — re-ingest required">Chunk overlap</Label>
                <Input type="number" value={cfg.INGEST_CHUNK_OVERLAP_TOKENS} onChange={v => set('INGEST_CHUNK_OVERLAP_TOKENS', v)} min="0" />
              </div>
              <div>
                <Label hint="Skip tiny chunks — re-ingest required">Min chunk size (chars)</Label>
                <Input type="number" value={cfg.INGEST_MIN_CHUNK_CHARS} onChange={v => set('INGEST_MIN_CHUNK_CHARS', v)} min="1" />
              </div>
              <div className="col-span-3">
                <Label hint='JSON object, e.g. {"team":"infosec"} — re-ingest required'>Corpus tags (JSON)</Label>
                <textarea
                  value={cfg.INGEST_CORPUS_TAGS ?? ''}
                  onChange={e => set('INGEST_CORPUS_TAGS', e.target.value)}
                  rows={2}
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 font-mono"
                />
              </div>
              <div>
                <Label hint="LLM labels per file — re-ingest required">Enrich metadata</Label>
                <select
                  value={cfg.INGEST_ENRICH_METADATA ?? 'false'}
                  onChange={e => set('INGEST_ENRICH_METADATA', e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
                >
                  <option value="false">false</option>
                  <option value="true">true</option>
                </select>
              </div>
              <div>
                <Label hint="PDF table extraction — re-ingest required">PDF table mode</Label>
                <select
                  value={cfg.INGEST_PDF_TABLE_MODE ?? 'auto'}
                  onChange={e => set('INGEST_PDF_TABLE_MODE', e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
                >
                  <option value="auto">auto</option>
                  <option value="markitdown_only">markitdown_only</option>
                </select>
              </div>
              <div>
                <Label hint="Spreadsheet chunking — re-ingest required">Excel markdown mode</Label>
                <Input value={cfg.INGEST_EXCEL_MARKDOWN_MODE ?? 'tabular'} onChange={v => set('INGEST_EXCEL_MARKDOWN_MODE', v)} />
              </div>
              <div>
                <Label hint="Flatten merged Excel cells — re-ingest required">Excel flatten merges</Label>
                <select
                  value={cfg.INGEST_EXCEL_FLATTEN_MERGES ?? 'true'}
                  onChange={e => set('INGEST_EXCEL_FLATTEN_MERGES', e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
                >
                  <option value="true">true</option>
                  <option value="false">false</option>
                </select>
              </div>
              <div>
                <Label hint="Minimum tabular chunk length">Tabular min chars</Label>
                <Input value={cfg.INGEST_TABULAR_MIN_CHUNK_CHARS ?? '20'} onChange={v => set('INGEST_TABULAR_MIN_CHUNK_CHARS', v)} />
              </div>
              <div>
                <Label hint="PIVOT_GROUP shape detection threshold">Tabular pivot threshold</Label>
                <Input value={cfg.INGEST_TABULAR_PIVOT_THRESHOLD ?? '0.5'} onChange={v => set('INGEST_TABULAR_PIVOT_THRESHOLD', v)} />
              </div>
                </>
              )}
              <div className="col-span-3">
                <Label hint="Instruction text sent to the reranker model">Rerank instruction</Label>
                <textarea
                  value={cfg.RERANK_INSTRUCTION ?? ''}
                  onChange={e => set('RERANK_INSTRUCTION', e.target.value)}
                  rows={2}
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 font-mono"
                />
              </div>
            </div>
          </SectionToggle>
        </div>
      )}
    </div>
  )
}

RetrievalSettingsCard.propTypes = {
  cfg: PropTypes.object.isRequired,
  defaultExpanded: PropTypes.bool,
  hideIngestFields: PropTypes.bool,
  set: PropTypes.func.isRequired,
  setCfg: PropTypes.func.isRequired,
}
SectionToggle.propTypes = {
  children: PropTypes.node,
  onToggle: PropTypes.func.isRequired,
  open: PropTypes.bool.isRequired,
  subtitle: PropTypes.string,
  title: PropTypes.string.isRequired,
}
TuningPresetButton.propTypes = {
  onClick: PropTypes.func.isRequired,
  preset: PropTypes.shape({
    description: PropTypes.string,
    id: PropTypes.string.isRequired,
    label: PropTypes.string.isRequired,
  }).isRequired,
  selected: PropTypes.bool.isRequired,
}
