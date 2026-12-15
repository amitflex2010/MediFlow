import { useState, type FormEvent } from 'react'
import { Alert, Button, FormField } from '../components/ui'

export function Login() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitted, setSubmitted] = useState(false)

  const onSubmit = (e: FormEvent) => { e.preventDefault(); setSubmitted(true) }

  return (
    <form onSubmit={onSubmit} style={{ maxWidth: 360 }}>
      <h1>Sign in</h1>
      {submitted && <Alert kind="info">Authentication is delivered in Sprint 2.</Alert>}
      <FormField id="email" label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      <FormField id="password" label="Password" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      <Button type="submit">Sign in</Button>
    </form>
  )
}
