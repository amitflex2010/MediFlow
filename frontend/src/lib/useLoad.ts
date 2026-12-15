import { useCallback, useEffect, useState } from 'react'
import { api } from './api'

export function useLoad<T>(path: string) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const reload = useCallback(() => {
    setLoading(true)
    api<T>(path).then((d) => { setData(d); setError('') }).catch((e: Error) => setError(e.message)).finally(() => setLoading(false))
  }, [path])
  useEffect(reload, [reload])
  return { data, error, loading, reload }
}
