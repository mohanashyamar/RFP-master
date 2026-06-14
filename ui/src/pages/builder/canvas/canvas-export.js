import { toPng, toSvg } from 'html-to-image'

const EXPORT_FILTER = (node) => {
  if (!(node instanceof HTMLElement)) return true
  const cls = node.classList
  if (cls?.contains('react-flow__minimap')) return false
  if (cls?.contains('react-flow__controls')) return false
  if (cls?.contains('react-flow__panel')) return false
  return true
}

export const exportReactFlowPng = async (containerEl, filename = 'canvas.png') => {
  if (!containerEl) return
  const viewport = containerEl.querySelector('.react-flow__viewport')
  if (!viewport) return
  const dataUrl = await toPng(viewport, {
    cacheBust: true,
    pixelRatio: 2,
    filter: EXPORT_FILTER,
  })
  const link = document.createElement('a')
  link.download = filename
  link.href = dataUrl
  link.click()
}

export const exportReactFlowSvg = async (containerEl, filename = 'canvas.svg') => {
  if (!containerEl) return
  const viewport = containerEl.querySelector('.react-flow__viewport')
  if (!viewport) return
  const dataUrl = await toSvg(viewport, {
    cacheBust: true,
    filter: EXPORT_FILTER,
  })
  const link = document.createElement('a')
  link.download = filename
  link.href = dataUrl
  link.click()
}
