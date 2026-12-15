import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Alert, Button, FormField } from '../components/ui'
import { post } from '../lib/api'

/** Used for both account activation and password reset (mode picks the endpoint). */
export function SetPassword({ mode }: { mode: 'activate' | 'reset' }) {
  const [params] = useSearchParams()
  const [token, setToken] = useState(params.get('token') ?? '')
  const [password, setPassword] = useState('')
  const [done, setDone] = useState(false)
  const [error, setError] = useState('')
  const path = mode === 'activate' ? '/auth/activate' : '/auth/password-reset/confirm'

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    try { await post(path, { token, password }); setDone(true) }
    catch (err) { setError(err instanceof Error ? err.message : 'Failed') }
  }

  if (done) return <Alert kind="success">Password saved. <Link to="/login">Sign in</Link></Alert>
  return (
    <form onSubmit={onSubmit} style={{ maxWidth: 360 }}>
      <h1>{mode === 'activate' ? 'Activate your account' : 'Reset password'}</h1>
      {error && <Alert kind="error">{error}</Alert>}
      {!params.get('token') && <FormField id="token" label="Token" required value={token} onChange={(e) => setToken(e.target.value)} />}
      <FormField id="new-password" label="New password (10+ characters, letters and digits)" type="password" required minLength={10} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      <Button type="submit">Save password</Button>
    </form>
  )
}

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)
  const onSubmit = async (e: FormEvent) => {
    e.preventDefault()
    await post('/auth/password-reset/request', { email }).catch(() => undefined)
    setSent(true)
  }
  if (sent) return <Alert kind="info">If the account exists, a reset link has been sent.</Alert>
  return (
    <form onSubmit={onSubmit} style={{ maxWidth: 360 }}>
      <h1>Forgot password</h1>
      <FormField id="email" label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      <Button type="submit">Send reset link</Button>
    </form>
  )
}
