import { useEffect, useRef } from 'react'

/** Keep the current nav link visible inside a horizontally scrolling header. */
export function useActiveNavScroll(pathname) {
  const ref = useRef(null)
  useEffect(() => {
    const active = ref.current?.querySelector('[aria-current="page"]')
    active?.scrollIntoView({ inline: 'nearest', block: 'nearest' })
  }, [pathname])
  return ref
}
