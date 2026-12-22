import { useEffect, useRef } from 'react'
import { readingPulse, type HomeState } from './home-api'

const IDLE_SECONDS = 180

export function useReadingReward(sha: string | undefined, receive: (snapshot: HomeState) => void) {
  const tab = useRef('')
  const queue = useRef(Promise.resolve())
  useEffect(() => {
    if (!sha) return
    tab.current ||= crypto.randomUUID()
    let lastActivity = performance.now()
    let pending = false
    let disposed = false
    function ping(allowActive = true) {
      if (allowActive && pending) return
      const remains = Math.max(0, Math.min(IDLE_SECONDS, Math.ceil(IDLE_SECONDS - (performance.now() - lastActivity) / 1000)))
      const active = allowActive && document.visibilityState === 'visible' && document.hasFocus() && remains > 0
      const data = { tab: tab.current, sha: sha!, active, active_until: active ? remains : 0 }
      pending = true
      queue.current = queue.current.catch(() => {}).then(async () => {
        if (disposed && active) return
        const state = await readingPulse(data)
        if (!disposed) receive(state)
      }).catch(() => {}).finally(() => { pending = false })
    }
    function activity() {
      const idle = performance.now() - lastActivity >= IDLE_SECONDS * 1000
      lastActivity = performance.now()
      if (idle) ping()
    }
    const tick = () => ping()
    const inactive = () => ping(false)
    const interval = window.setInterval(tick, 10_000)
    const inputs = ['pointerdown', 'keydown', 'wheel', 'touchstart']
    inputs.forEach(name => window.addEventListener(name, activity, { capture: true, passive: true }))
    document.addEventListener('visibilitychange', tick)
    window.addEventListener('focus', tick)
    window.addEventListener('blur', inactive)
    window.addEventListener('pagehide', inactive)
    ping()
    return () => {
      disposed = true
      inactive()
      clearInterval(interval)
      inputs.forEach(name => window.removeEventListener(name, activity, true))
      document.removeEventListener('visibilitychange', tick)
      window.removeEventListener('focus', tick)
      window.removeEventListener('blur', inactive)
      window.removeEventListener('pagehide', inactive)
    }
  }, [sha, receive])
}
