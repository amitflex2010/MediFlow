import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { Alert, Button, FormField } from '../components/ui'
import { post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { localToday } from '../lib/dates'

export function Register() {
  const { me, role, adoptToken } = useAuth()
  const nav = useNavigate()
  const [f, setF] = useState({ first_name: '', last_name: '', date_of_birth: '', gender: 'female', mobile: '', email: '', password: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  if (me) return <Navigate to={role === 'patient' ? '/my/profiles' : '/'} replace />

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setError('')
    try {
      const t = await post<{ access_token: string }>('/auth/register-patient', { ...f, last_name: f.last_name || null })
      await adoptToken(t.access_token)
      nav('/my/profiles')
    } catch (x) { setError((x as Error).message) } finally { setBusy(false) }
  }

  return (
    <form onSubmit={submit} style={{ maxWidth: 420 }}>
      <h1>Create a patient account</h1>
      {error && <Alert kind="error">{error}</Alert>}
      <FormField id="first" label="First name" required value={f.first_name} onChange={set('first_name')} />
      <FormField id="last" label="Last name" value={f.last_name} onChange={set('last_name')} />
      <FormField id="dob" label="Date of birth" type="date" required max={localToday()} value={f.date_of_birth} onChange={set('date_of_birth')} />
      <div style={{ marginBottom: '1rem' }}>
        <label htmlFor="gender"><strong>Gender</strong></label><br />
        <select id="gender" value={f.gender} onChange={set('gender')}>
          <option value="female">Female</option><option value="male">Male</option>
          <option value="other">Other</option><option value="undisclosed">Prefer not to say</option>
        </select>
      </div>
      <FormField id="mobile" label="Mobile number" type="tel" required value={f.mobile} onChange={set('mobile')} />
      <FormField id="email" label="Email" type="email" required autoComplete="username" value={f.email} onChange={set('email')} />
      <FormField id="pw" label="Password (10+ characters, letters and digits)" type="password" required minLength={10} autoComplete="new-password" value={f.password} onChange={set('password')} />
      <Button type="submit" disabled={busy}>{busy ? 'Creating…' : 'Create account'}</Button>
      <p>Already registered? <Link to="/login">Sign in</Link></p>
    </form>
  )
}
