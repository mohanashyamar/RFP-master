import { LIBRARY_BLOCKS } from './pipeline-blocks'
import { OPTIONAL_PIPELINE_BLOCKS } from './pipeline-extension-blocks'

export const PIPELINE_PALETTE_SECTIONS = [
  {
    id: 'pipeline',
    label: 'Pipeline',
    blocks: LIBRARY_BLOCKS.map((b) => ({
      id: b.id,
      label: b.label,
      hint: 'Core block',
      kind: 'block',
    })),
  },
  {
    id: 'extensions',
    label: 'Extensions',
    blocks: OPTIONAL_PIPELINE_BLOCKS.map((b) => ({
      id: b.id,
      label: b.label,
      hint: 'Drag onto canvas between connected blocks',
      kind: 'optional',
      parentBlock: b.parentBlock,
    })),
  },
  {
    id: 'retrieval',
    label: 'Retrieval shortcuts',
    blocks: [
      { id: 'retrieve', label: 'Hybrid search', hint: 'Search block inspector', kind: 'block' },
      { id: 'hyde', label: 'HyDE expansion', hint: 'Inspector → Search', kind: 'inspector', blockId: 'retrieve' },
    ],
  },
]

export function filterPaletteSections(query) {
  const q = String(query || '').trim().toLowerCase()
  if (!q) return PIPELINE_PALETTE_SECTIONS
  return PIPELINE_PALETTE_SECTIONS
    .map((section) => ({
      ...section,
      blocks: section.blocks.filter(
        (b) =>
          b.label.toLowerCase().includes(q)
          || b.id.toLowerCase().includes(q)
          || (b.hint && b.hint.toLowerCase().includes(q)),
      ),
    }))
    .filter((section) => section.blocks.length > 0)
}
