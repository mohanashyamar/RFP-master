const CLIPBOARD_OFFSET = 24

export function copyStructureCanvasSelection(nodes) {
  const selected = nodes.filter((n) => n.selected)
  if (!selected.length) return null
  return {
    nodes: selected.map((n) => ({
      id: n.id,
      position: { ...n.position },
    })),
  }
}

export function pasteStructureCanvasPositions(clipboard, setNodes, persistLayout) {
  if (!clipboard?.nodes?.length) return false
  const idSet = new Set(clipboard.nodes.map((n) => n.id))
  setNodes((nds) => {
    const next = nds.map((n) => {
      if (!idSet.has(n.id)) return n
      const clip = clipboard.nodes.find((c) => c.id === n.id)
      if (!clip) return n
      return {
        ...n,
        selected: true,
        position: {
          x: clip.position.x + CLIPBOARD_OFFSET,
          y: clip.position.y + CLIPBOARD_OFFSET,
        },
      }
    })
    persistLayout?.(next)
    return next
  })
  return true
}
