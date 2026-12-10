import { useEffect } from 'react'

const BAR_HEIGHT = 56  // never hide while the page is still at the top
const MIN_DELTA = 6    // ignore tiny scrolls (touch jitter)

/** Pure decision: hide when scrolling down past the bar, show again when scrolling up. */
export function nextHidden(previous: boolean, y: number, lastY: number): boolean {
  if (y < BAR_HEIGHT) return false
  const delta = y - lastY
  if (Math.abs(delta) < MIN_DELTA) return previous
  return delta > 0
}

/** Toggles the `app-bar-hidden` class on <body>; the stylesheet decides what hides (only on mobile). */
export function useHideOnScroll() {
  useEffect(() => {
    let lastY = window.scrollY
    let hidden = false
    const onScroll = () => {
      const y = window.scrollY
      const next = nextHidden(hidden, y, lastY)
      if (Math.abs(y - lastY) >= MIN_DELTA || y < BAR_HEIGHT) lastY = y
      if (next !== hidden) {
        hidden = next
        document.body.classList.toggle('app-bar-hidden', hidden)
      }
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      window.removeEventListener('scroll', onScroll)
      document.body.classList.remove('app-bar-hidden')
    }
  }, [])
}
