import { useCallback, useEffect, useState } from 'react'
import { api } from './api'

/** Loads `path`; pass enabled=false to hold off (e.g. until a selection is made). */
export function useLoad<T>(path: string, enabled = true) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(enabled)
  const reload = useCallback(() => {
    if (!enabled) { setData(null); setLoading(false); return }
    setLoading(true)
    api<T>(path).then((d) => { setData(d); setError('') }).catch((e: Error) => setError(e.message)).finally(() => setLoading(false))
  }, [path, enabled])
  useEffect(reload, [reload])
  return { data, error, loading, reload }
}
