import assert from 'node:assert/strict'
import test from 'node:test'
import { horizontalSpread, resolveCanvasPositions } from './canvas-layout-merge.js'

test('horizontalSpread returns max x delta', () => {
  const spread = horizontalSpread({
    a: { x: 40, y: 0 },
    b: { x: 560, y: 100 },
  })
  assert.equal(spread, 520)
})

test('discards stretched saved layout for small org', () => {
  const computed = {
    org: { x: 40, y: 0 },
    coll: { x: 560, y: 0 },
  }
  const saved = {
    org: { x: 340, y: 0 },
    coll: { x: 1240, y: 400 },
  }
  const { positions, discardedStretchedSaved } = resolveCanvasPositions({
    computed,
    saved,
    nodeCount: 2,
  })
  assert.equal(discardedStretchedSaved, true)
  assert.equal(positions.org.x, 40)
  assert.equal(positions.coll.x, 560)
})

test('keeps saved nudge near computed', () => {
  const computed = {
    org: { x: 40, y: 0 },
    coll: { x: 560, y: 0 },
  }
  const saved = {
    org: { x: 55, y: 10 },
    coll: { x: 580, y: 20 },
  }
  const { positions, discardedStretchedSaved } = resolveCanvasPositions({
    computed,
    saved,
    nodeCount: 2,
  })
  assert.equal(discardedStretchedSaved, false)
  assert.equal(positions.org.x, 55)
  assert.equal(positions.coll.x, 580)
})
