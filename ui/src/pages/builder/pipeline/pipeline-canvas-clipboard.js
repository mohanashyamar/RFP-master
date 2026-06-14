const CLIPBOARD_OFFSET = 24

export function copyPipelineCanvasSelection(nodes) {
  const selected = nodes.filter((n) => n.selected)
  if (!selected.length) return null
  return {
    nodes: selected.map((n) => ({
      id: n.id,
      position: { ...n.position },
    })),
  }
}

export function pastePipelineCanvasPositions(clipboard, nodes, setNodes) {
  if (!clipboard?.nodes?.length) return false
  const idSet = new Set(clipboard.nodes.map((n) => n.id))
  setNodes((nds) =>
    nds.map((n) => {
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
    }),
  )
  return true
}
