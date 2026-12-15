import { useEffect } from 'react'

/** Calls `fn` every `ms` while the page is visible, so queue screens stay current without a manual reload. */
export function useRefresh(fn: () => void, ms = 15000) {
  useEffect(() => {
    const id = setInterval(() => { if (document.visibilityState === 'visible') fn() }, ms)
    return () => clearInterval(id)
  }, [fn, ms])
}
