/** Capture / restore organization structure parent links for canvas undo. */

export function captureHierarchySnapshot(flatNodes) {
  if (!Array.isArray(flatNodes)) return {}
  return Object.fromEntries(
    flatNodes.map((node) => [
      node.id,
      {
        parent_id: node.parent_id ?? null,
        sort_order: node.sort_order ?? 0,
      },
    ]),
  )
}

export async function restoreHierarchySnapshot({
  target,
  currentNodes,
  moveNode,
  detachNode,
}) {
  if (!target || !Array.isArray(currentNodes)) return
  const currentById = Object.fromEntries(currentNodes.map((node) => [node.id, node]))
  for (const [nodeId, desired] of Object.entries(target)) {
    const node = currentById[nodeId]
    if (!node || node.type === 'organization') continue
    const currentParent = node.parent_id ?? null
    const desiredParent = desired.parent_id ?? null
    const currentOrder = node.sort_order ?? 0
    const desiredOrder = desired.sort_order ?? 0
    if (currentParent === desiredParent && currentOrder === desiredOrder) continue
    if (!desiredParent) {
      if (currentParent) {
        await detachNode({ nodeId })
      }
    } else {
      await moveNode({
        nodeId,
        body: { parent_id: desiredParent, sort_order: desiredOrder },
      })
    }
  }
}
