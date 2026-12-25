import { useEffect, useRef } from 'react'

const TURNSTILE_SCRIPT_ID = 'cf-turnstile-script'
const TURNSTILE_SCRIPT_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'

const loadTurnstileScript = () =>
  new Promise((resolve, reject) => {
    if (typeof window === 'undefined') {
      resolve(null)
      return
    }
    if (window.turnstile) {
      resolve(window.turnstile)
      return
    }
    const existing = document.getElementById(TURNSTILE_SCRIPT_ID)
    if (existing) {
      existing.addEventListener('load', () => resolve(window.turnstile), { once: true })
      existing.addEventListener('error', reject, { once: true })
      return
    }
    const script = document.createElement('script')
    script.id = TURNSTILE_SCRIPT_ID
    script.src = TURNSTILE_SCRIPT_SRC
    script.async = true
    script.defer = true
    script.onload = () => resolve(window.turnstile)
    script.onerror = reject
    document.head.appendChild(script)
  })

/**
 * Renders Cloudflare Turnstile ONLY when siteKey is provided.
 * Passes the verified token to onVerify and resets cleanly when resetKey increments.
 */
export const TurnstileWidget = ({ siteKey, onVerify, onExpire, resetKey = 0 }) => {
  const containerRef = useRef(null)
  const widgetIdRef = useRef(null)
  const onVerifyRef = useRef(onVerify)
  const onExpireRef = useRef(onExpire)
  onVerifyRef.current = onVerify
  onExpireRef.current = onExpire

  useEffect(() => {
    if (!siteKey) return undefined
    let cancelled = false

    loadTurnstileScript()
      .then((turnstile) => {
        if (cancelled || !turnstile || !containerRef.current) return
        if (widgetIdRef.current !== null) {
          try {
            turnstile.remove(widgetIdRef.current)
          } catch {
            // ignore cleanup errors
          }
          widgetIdRef.current = null
        }
        widgetIdRef.current = turnstile.render(containerRef.current, {
          sitekey: siteKey,
          theme: 'light',
          callback: (token) => onVerifyRef.current?.(token || ''),
          'expired-callback': () => {
            onVerifyRef.current?.('')
            onExpireRef.current?.()
          },
          'error-callback': () => {
            onVerifyRef.current?.('')
          },
        })
      })
      .catch(() => {
        onVerifyRef.current?.('')
      })

    return () => {
      cancelled = true
      if (widgetIdRef.current !== null && window.turnstile) {
        try {
          window.turnstile.remove(widgetIdRef.current)
        } catch {
          // ignore cleanup errors
        }
        widgetIdRef.current = null
      }
    }
  }, [siteKey])

  useEffect(() => {
    if (resetKey > 0 && widgetIdRef.current !== null && window.turnstile) {
      try {
        window.turnstile.reset(widgetIdRef.current)
      } catch {
        // ignore reset errors
      }
      onVerifyRef.current?.('')
    }
  }, [resetKey])

  if (!siteKey) return null
  return <div ref={containerRef} className="my-2 flex justify-center" data-testid="turnstile-widget" />
}

export default TurnstileWidget
