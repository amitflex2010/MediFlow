import { useEffect, useState } from 'react'
import { Alert, Loading } from '../components/ui'
import { api } from '../lib/api'

export function Home() {
  const [state, setState] = useState<'loading' | 'ok' | 'error'>('loading')
  useEffect(() => {
    api<{ status: string; database: string }>('/ready')
      .then(() => setState('ok'))
      .catch(() => setState('error'))
  }, [])
  return (
    <>
      <h1>Welcome to MediFlow</h1>
      {state === 'loading' && <Loading label="Checking backend" />}
      {state === 'ok' && <Alert kind="success">Backend and database are reachable.</Alert>}
      {state === 'error' && <Alert kind="error">Backend is not reachable.</Alert>}
    </>
  )
}
