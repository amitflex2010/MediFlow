import { useState, type FormEvent } from 'react'
import { ApiError, patch } from '../lib/api'
import { ADDRESS } from '../lib/clinicForm'
import { EMERGENCY, toContactForm, toContactPatch, type Contact } from '../lib/contactForm'
import { Alert, Button, FormField } from './ui'

/** The server names the field it refused; say that rather than "Invalid request". */
export function reason(x: unknown) {
  const details = x instanceof ApiError && Array.isArray(x.details) ? (x.details as { field: string; message: string }[]) : []
  if (!details.length) return (x as Error).message
  return details.map((d) => `${d.field.replace('body.', '').replaceAll('_', ' ').replaceAll('.', ' ')}: ${d.message.replace('Value error, ', '')}`).join('; ')
}

/** Front desk: contact details only. Name, date of birth and gender identify the patient and stay fixed. */
export function ContactEdit<T extends Contact>({ path, patient, onSaved }: { path: string; patient: T; onSaved: (p: T) => void }) {
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(() => toContactForm(patient))
  const [err, setErr] = useState('')
  const [saved, setSaved] = useState(false)

  const save = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try {
      const next = await patch<T>(path, toContactPatch(form))
      setForm(toContactForm(next)); setOpen(false); setSaved(true); onSaved(next)
    } catch (x) { setErr(reason(x)) }
  }

  if (!open) {
    return (
      <>
        {saved && <Alert kind="success">Details saved.</Alert>}
        <p><Button variant="secondary" onClick={() => { setForm(toContactForm(patient)); setSaved(false); setOpen(true) }}>Edit contact details</Button></p>
      </>
    )
  }
  return (
    <form onSubmit={save} aria-label="Edit contact details">
      <h3>Contact details</h3>
      {err && <Alert kind="error">{err}</Alert>}
      <FormField id="pc-mobile" label="Mobile" type="tel" value={form.mobile} onChange={(e) => setForm({ ...form, mobile: e.target.value })} />
      <FormField id="pc-email" label="Email" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
      {ADDRESS.map(([key, label]) => (
        <FormField key={key} id={`pc-${key}`} label={label} value={form.address[key]}
          onChange={(e) => setForm({ ...form, address: { ...form.address, [key]: e.target.value } })} />
      ))}
      {EMERGENCY.map(([key, label]) => (
        <FormField key={key} id={`pc-e-${key}`} label={label} value={form.emergency[key]}
          onChange={(e) => setForm({ ...form, emergency: { ...form.emergency, [key]: e.target.value } })} />
      ))}
      <p><Button type="submit">Save details</Button>{' '}<Button type="button" variant="secondary" onClick={() => { setOpen(false); setErr('') }}>Cancel</Button></p>
    </form>
  )
}
