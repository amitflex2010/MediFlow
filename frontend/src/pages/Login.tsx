import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { ClinicArt } from '../components/art'
import { Icon } from '../components/icons'
import { Alert, Button, FormField } from '../components/ui'
import { useAuth } from '../lib/auth'

export function Login() {
  const { me, login } = useAuth()
  const nav = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (me) return <Navigate to="/" replace />

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setError('')
    try { await login(email, password); nav('/') }
    catch (err) { setError(err instanceof Error ? err.message : 'Sign in failed') }
    finally { setBusy(false) }
  }

  return (
    <div className="landing">
      <section className="hero" aria-label="About MediFlow">
        <h2>Appointments, queue, records and billing for your clinic.</h2>
        <ul>
          <li><Icon name="calendar" size={20} />Book and move appointments</li>
          <li><Icon name="queue" size={20} />See who is waiting</li>
          <li><Icon name="file" size={20} />Prescriptions and reports in one place</li>
          <li><Icon name="bill" size={20} />Raise and print bills</li>
        </ul>
        <ClinicArt />
      </section>
      <form onSubmit={onSubmit} className="signin">
      <p className="signin-brand"><span><Icon name="logo" size={28} /></span>MediFlow</p>
      <h1>Sign in</h1>
      {error && <Alert kind="error">{error}</Alert>}
      <FormField id="email" label="Email" type="email" required autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
      <FormField id="password" label="Password" type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      <Button type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</Button>
      <p><Link to="/forgot-password">Forgot password?</Link></p>
      <p>New patient? <Link to="/register">Create an account</Link></p>
      </form>
    </div>
  )
}
