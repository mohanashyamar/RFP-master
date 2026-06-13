import assert from 'node:assert/strict'
import test from 'node:test'
import {
  buildProductStorageKey,
  getStoredValue,
  setStoredValue,
  TEMPLATE_DRAG_MIME,
  writeTemplateDragId,
} from './product-storage-keys.js'

test('buildProductStorageKey uses rag-studio prefix', () => {
  assert.equal(buildProductStorageKey('active-org-id'), 'rag-studio:active-org-id')
})

test('setStoredValue writes canonical key only', () => {
  const storage = new Map()
  const backing = {
    getItem: (key) => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, value),
    removeItem: (key) => storage.delete(key),
  }
  setStoredValue(backing, 'last-org-id', 'org-a')
  assert.equal(storage.get('rag-studio:last-org-id'), 'org-a')
  assert.equal(storage.has('rfp-product:last-org-id'), false)
})

test('getStoredValue reads canonical key', () => {
  const storage = new Map([['rag-studio:active-org-id', 'org-b']])
  const backing = {
    getItem: (key) => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, value),
    removeItem: (key) => storage.delete(key),
  }
  assert.equal(getStoredValue(backing, 'active-org-id'), 'org-b')
})

test('writeTemplateDragId sets rag-studio mime', () => {
  const values = new Map()
  const dataTransfer = {
    setData: (type, value) => values.set(type, value),
    getData: (type) => values.get(type) ?? '',
  }
  writeTemplateDragId(dataTransfer, 'general-qa')
  assert.equal(values.get(TEMPLATE_DRAG_MIME), 'general-qa')
  assert.equal(values.has('application/x-rfp-template-id'), false)
})
