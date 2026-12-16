import { useState } from 'react'
import { post } from '../lib/api'
import { Alert, Button } from './ui'

export interface Invitable { email: string | null; email_verified?: boolean; is_minor?: boolean; login?: 'none' | 'invited' | 'active' }

/** Lets the front desk invite a patient to sign in. The patient chooses their own password by email. */
export function LoginInvite<T extends Invitable>({ path, patient, onSent }: { path: string; patient: T; onSent: (p: T) => void }) {
  const [err, setErr] = useState('')
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)

  const invite = async () => {
    setErr(''); setSent(false); setBusy(true)
    try { onSent(await post<T>(`${path}/invite`)); setSent(true) }
    catch (x) { setErr((x as Error).message) }
    finally { setBusy(false) }
  }

  const ready = !!patient.email && !!patient.email_verified
  const note = patient.login === 'active' ? 'This record is already linked to a patient login, their own or a family member’s.'
    : patient.is_minor ? 'A child is added by a parent from their own account.'
      : !ready ? "Verify the patient's email to invite them to sign in."
        : patient.login === 'invited' ? `Invitation sent to ${patient.email}. Waiting for the patient to choose a password.` : ''

  return (
    <section aria-label="Patient login" style={{ margin: '.75rem 0' }}>
      {err && <Alert kind="error">{err}</Alert>}
      {sent && <Alert kind="success">Invitation emailed.</Alert>}
      {note && <p className="muted">{note}</p>}
      {patient.login !== 'active' && !patient.is_minor && ready && (
        <Button variant="secondary" disabled={busy} onClick={invite}>{patient.login === 'invited' ? 'Send invitation again' : 'Invite to patient login'}</Button>
      )}
    </section>
  )
}
