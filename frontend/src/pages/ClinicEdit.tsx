import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Alert, Button, FormField, Loading, Modal } from '../components/ui'
import { api, patch } from '../lib/api'
import { ADDRESS, DAYS, hoursProblem, nextPeriod, toForm, toPatch, type Clinic, type ClinicForm, type Period } from '../lib/clinicForm'
import { useLoad } from '../lib/useLoad'

export function ClinicEdit() {
  const { id } = useParams()
  const { data, error, loading, reload } = useLoad<Clinic>(`/clinics/${id}`)
  if (error) return <><h1>Edit clinic</h1><Alert kind="error">{error}</Alert></>
  if (!data) return loading ? <Loading /> : null
  return <Editor key={data.id} clinic={data} reload={reload} />
}

function Editor({ clinic, reload }: { clinic: Clinic; reload: () => void }) {
  const [form, setForm] = useState<ClinicForm>(() => toForm(clinic))
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const set = (k: 'name' | 'phone' | 'email' | 'timezone' | 'windowDays' | 'noticeHours' | 'cutoffHours') =>
    (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })
  const active = clinic.status === 'active'

  const run = async (work: () => Promise<unknown>, done: string) => {
    setMsg(''); setErr(''); setBusy(true)
    try { await work(); setMsg(done); reload() } catch (x) { setErr((x as Error).message) } finally { setBusy(false) }
  }
  const save = (e: FormEvent) => {
    e.preventDefault()
    const problem = hoursProblem(form)
    if (problem) { setMsg(''); setErr(problem); return }
    // read the clinic again first, so settings changed elsewhere meanwhile (Messages page) are kept
    run(async () => patch(`/clinics/${clinic.id}`, toPatch(form, await api<Clinic>(`/clinics/${clinic.id}`))), 'Clinic saved.')
  }
  const setStatus = (status: string) => {
    setConfirming(false)
    run(() => patch(`/clinics/${clinic.id}`, { status }), status === 'active' ? 'Clinic reactivated.' : 'Clinic deactivated.')
  }
  const setDay = (day: string, periods: Period[]) => setForm({ ...form, hours: { ...form.hours, [day]: periods } })

  return (
    <>
      <p><Link to="/clinics">← Clinics</Link></p>
      <h1>Edit {clinic.name}</h1>
      <p>Code {clinic.code} · {active ? 'Active' : 'Not active: no new bookings'}</p>
      <form onSubmit={save} style={{ maxWidth: 560 }}>
        <h2>Details</h2>
        <FormField id="ce-name" label="Clinic name" required minLength={2} value={form.name} onChange={set('name')} />
        <FormField id="ce-phone" label="Phone" maxLength={30} value={form.phone} onChange={set('phone')} />
        <FormField id="ce-email" label="Email" type="email" value={form.email} onChange={set('email')} />
        <FormField id="ce-tz" label="Time zone" required value={form.timezone} onChange={set('timezone')} />
        <p>Changing the time zone moves every doctor's hours; existing bookings keep their times.</p>

        <h2>Address</h2>
        <p>Printed on prescriptions and bills. Patients can search by city.</p>
        {ADDRESS.map(([key, label]) => (
          <FormField key={key} id={`ce-${key}`} label={label} value={form.address[key]}
            onChange={(e) => setForm({ ...form, address: { ...form.address, [key]: e.target.value } })} />
        ))}

        <h2>Opening hours</h2>
        <p>Doctors can only be booked inside these hours. A day without hours is closed. Leave every day empty to set no limit. Appointments already booked are not changed.</p>
        {DAYS.map(([day, name]) => (
          <fieldset key={day} style={{ marginBottom: '.5rem' }}>
            <legend>{name}</legend>
            {form.hours[day].map((p, i) => (
              <p key={i} style={{ margin: '.25rem 0' }}>
                {(['open', 'close'] as const).map((edge) => (
                  <label key={edge} style={{ marginRight: '.75rem' }}>
                    {edge === 'open' ? 'Opens' : 'Closes'}{' '}
                    <input type="time" required value={p[edge]} aria-label={`${name} ${edge === 'open' ? 'opens' : 'closes'}`}
                      onChange={(e) => setDay(day, form.hours[day].map((x, j) => (j === i ? { ...x, [edge]: e.target.value } : x)))} />
                  </label>
                ))}
                <Button type="button" variant="secondary" aria-label={`Remove ${name} hours`} onClick={() => setDay(day, form.hours[day].filter((_, j) => j !== i))}>Remove</Button>
              </p>
            ))}
            <Button type="button" variant="secondary" aria-label={`Add ${name} hours`} onClick={() => setDay(day, [...form.hours[day], nextPeriod(form.hours[day])])}>
              {form.hours[day].length ? 'Add another period' : 'Add hours'}
            </Button>
          </fieldset>
        ))}

        <h2>Booking rules for patients</h2>
        <p>Leave a box empty to use the standard rule.</p>
        <FormField id="ce-window" label="How many days ahead can be booked (standard 60)" type="number" min="1" max="365" step="1" value={form.windowDays} onChange={set('windowDays')} />
        <FormField id="ce-notice" label="Latest booking, hours before the appointment (standard 2)" type="number" min="0" max="336" step="any" value={form.noticeHours} onChange={set('noticeHours')} />
        <FormField id="ce-cutoff" label="Latest cancel or move, hours before the appointment (standard 4)" type="number" min="0" max="336" step="any" value={form.cutoffHours} onChange={set('cutoffHours')} />

        {msg && <Alert kind="success">{msg}</Alert>}
        {err && <Alert kind="error">{err}</Alert>}
        <Button type="submit" disabled={busy}>Save clinic</Button>
      </form>

      <h2 style={{ marginTop: '2rem' }}>{active ? 'Deactivate' : 'Reactivate'}</h2>
      {active
        ? <Button variant="secondary" disabled={busy} onClick={() => setConfirming(true)}>Deactivate clinic</Button>
        : <Button variant="secondary" disabled={busy} onClick={() => setStatus('active')}>Reactivate clinic</Button>}
      <Modal title={`Deactivate ${clinic.name}?`} open={confirming} onClose={() => setConfirming(false)}>
        <p>Nobody can make new bookings here until it is reactivated. Existing appointments and records stay.</p>
        <p><Button onClick={() => setStatus('inactive')}>Yes, deactivate</Button></p>
      </Modal>
    </>
  )
}
