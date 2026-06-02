/** Merge computed hierarchy layout with localStorage positions (avoid stretched legacy saves). */

const COMPACT_LAYOUT_MAX_NODES = 12
const NUDGE_MAX_PX = 200
const NUDGE_MAX_Y_PX = 160
const STRETCHED_SPREAD_RATIO = 1.4
const SMALL_ORG_SPREAD_CAP = 520

export const horizontalSpread = (positions) => {
  const entries = Object.values(positions || {})
  if (entries.length < 2) return 0
  const xs = entries.map((p) => p.x)
  return Math.max(...xs) - Math.min(...xs)
}

/**
 * @returns {{ positions: Record<string, {x: number, y: number}>, discardedStretchedSaved: boolean }}
 */
export const resolveCanvasPositions = ({ computed, saved, nodeCount }) => {
  if (!saved || Object.keys(saved).length === 0) {
    return { positions: { ...computed }, discardedStretchedSaved: false }
  }

  const savedSpread = horizontalSpread(saved)
  const computedSpread = horizontalSpread(computed)
  const isSmallOrg = nodeCount > 0 && nodeCount <= COMPACT_LAYOUT_MAX_NODES
  const stretchThreshold = Math.max(
    computedSpread * STRETCHED_SPREAD_RATIO,
    nodeCount <= 4 ? SMALL_ORG_SPREAD_CAP : 0,
  )
  const stretchedGlobally =
    isSmallOrg
    && nodeCount >= 2
    && computedSpread > 0
    && savedSpread > stretchThreshold

  if (stretchedGlobally) {
    return { positions: { ...computed }, discardedStretchedSaved: true }
  }

  const merged = { ...computed }
  for (const [id, comp] of Object.entries(computed)) {
    const savedPos = saved[id]
    if (!savedPos) continue
    const dx = Math.abs(savedPos.x - comp.x)
    const dy = Math.abs(savedPos.y - comp.y)
    if (dx <= NUDGE_MAX_PX && dy <= NUDGE_MAX_Y_PX) {
      merged[id] = savedPos
    }
  }
  return { positions: merged, discardedStretchedSaved: false }
}
