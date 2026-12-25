import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const WIDGET_PATH = resolve(__dirname, '../../public/rag-widget.js')
const WIDGET_SOURCE = readFileSync(WIDGET_PATH, 'utf-8')

function loadWidgetIntoWindow() {
  // Execute the IIFE in the current jsdom window
  const fn = new Function(WIDGET_SOURCE)
  fn()
}

describe('rag-widget.js (Zero-Dependency Shadow-DOM Chat Widget)', () => {
  beforeEach(() => {
    document.body.textContent = ''
    delete window.RagStudioWidget
    loadWidgetIntoWindow()
  })

  afterEach(() => {
    window.RagStudioWidget?.destroy()
    vi.restoreAllMocks()
  })

  it('contains attachShadow and zero unsafe HTML sinks', () => {
    expect(WIDGET_SOURCE).toContain('attachShadow')
    expect(WIDGET_SOURCE).not.toMatch(/innerHTML|outerHTML|insertAdjacentHTML|document\.write/)
  })

  it('mounts inside Shadow DOM, toggles drawer, and closes on Escape', () => {
    const inst = window.RagStudioWidget.init({
      apiBase: 'https://rag.example.com',
      apiKey: 'sk-test-key',
      model: 'rag:docs',
      title: 'Docs Assistant',
      theme: 'dark',
      position: 'bottom-left',
      welcome: 'Hello from Docs!',
    })

    const host = document.getElementById('rag-studio-widget-host')
    expect(host).not.toBeNull()
    expect(host.getAttribute('data-theme')).toBe('dark')
    expect(inst.shadow).toBe(host.shadowRoot)

    const launcher = inst.shadow.querySelector('.launcher')
    const drawer = inst.shadow.querySelector('.drawer')
    expect(drawer.classList.contains('open')).toBe(false)
    expect(inst.shadow.querySelector('.bubble').textContent).toBe('Hello from Docs!')

    launcher.click()
    expect(drawer.classList.contains('open')).toBe(true)
    expect(launcher.getAttribute('aria-expanded')).toBe('true')

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    expect(drawer.classList.contains('open')).toBe(false)
  })

  it('parses SSE chat.completion.chunk frames and terminal [DONE]', () => {
    const raw =
      'data: {"id":"chatcmpl-1","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"role":"assistant"},"finish_reason":null}]}\n\n' +
      'data: {"id":"chatcmpl-1","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"content":"Hello "},"finish_reason":null}]}\n\n' +
      'data: {"id":"chatcmpl-1","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"content":"world"},"finish_reason":"stop"}],"citations":[{"index":1,"source":"policy.pdf","page":2,"snippet":"Encryption is required."}]}\n\n' +
      'data: [DONE]\n\n'

    const parsed = window.RagStudioWidget.parseSseEvents(raw)
    expect(parsed.remainder).toBe('')
    expect(parsed.events).toHaveLength(4)
    expect(parsed.events[1].data.choices[0].delta.content).toBe('Hello ')
    expect(parsed.events[2].data.citations[0].source).toBe('policy.pdf')
    expect(parsed.events[3].done).toBe(true)
  })

  it('streams SSE tokens, renders expandable citations, and neutralizes XSS payloads', async () => {
    const xssPayload = '<img src=x onerror="window.__xss=1"><script>window.__xss=2</script>'
    const ssePayload =
      'data: {"id":"chatcmpl-2","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"role":"assistant"},"finish_reason":null}]}\n\n' +
      `data: ${JSON.stringify({
        id: 'chatcmpl-2',
        object: 'chat.completion.chunk',
        choices: [{ index: 0, delta: { content: `Safe answer: ${xssPayload}` }, finish_reason: null }],
      })}\n\n` +
      `data: ${JSON.stringify({
        id: 'chatcmpl-2',
        object: 'chat.completion.chunk',
        choices: [{ index: 0, delta: {}, finish_reason: 'stop' }],
        citations: [{ index: 1, source: 'security.pdf', page: 4, score: 0.91, snippet: xssPayload }],
      })}\n\n` +
      'data: [DONE]\n\n'

    const encoder = new TextEncoder()
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode(ssePayload))
        controller.close()
      },
    })

    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      body: stream,
    })
    vi.stubGlobal('fetch', fetchMock)

    const inst = window.RagStudioWidget.init({
      apiBase: 'https://rag.example.com',
      apiKey: 'sk-org-secret',
      model: 'rag:sec-kb',
    })
    inst.open()

    const input = inst.shadow.querySelector('.input')
    const form = inst.shadow.querySelector('.composer')
    input.value = 'What is our encryption policy?'
    form.dispatchEvent(new Event('submit', { cancelable: true }))

    await vi.waitFor(() => {
      const chips = inst.shadow.querySelectorAll('.cite-chip')
      expect(chips.length).toBe(1)
    })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, opts] = fetchMock.mock.calls[0]
    expect(url).toBe('https://rag.example.com/v1/chat/completions')
    expect(opts.headers.Authorization).toBe('Bearer sk-org-secret')

    const bubbles = inst.shadow.querySelectorAll('.bubble')
    const replyBubble = bubbles[bubbles.length - 1]
    expect(replyBubble.textContent).toContain('Safe answer:')
    expect(replyBubble.textContent).toContain('<img src=x')
    expect(replyBubble.querySelector('img')).toBeNull()
    expect(replyBubble.querySelector('script')).toBeNull()

    const chip = inst.shadow.querySelector('.cite-chip')
    expect(chip.textContent).toContain('[1] security.pdf (p. 4)')
    chip.click()
    const snippet = inst.shadow.querySelector('.cite-snippet')
    expect(snippet).not.toBeNull()
    expect(snippet.textContent).toBe(xssPayload)
    expect(snippet.querySelector('img')).toBeNull()
    expect(window.__xss).toBeUndefined()
  })
})
