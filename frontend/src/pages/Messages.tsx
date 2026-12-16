import { useState, type FormEvent } from 'react'
import { useClinic } from '../components/ClinicSelect'
import { Alert, Button, FormField, Loading, Table } from '../components/ui'
import { del, post, put } from '../lib/api'
import { newKey } from '../lib/money'
import { useLoad } from '../lib/useLoad'

interface Row { id: string; event: string; patient_name: string; destination: string; status: string; attempts: number; last_error: string | null; created_at: string }
interface Template { event: string; label: string; subject: string; body: string; fields: string[]; custom: boolean }
type Settings = Record<'no_show_followup' | 'new_registrations' | 'daily_summary' | 'failed_alert', boolean>
const SWITCHES: [keyof Settings, string][] = [
  ['no_show_followup', 'Message patients who miss an appointment'],
  ['new_registrations', 'Tell admins and reception about new patient registrations (at most hourly)'],
  ['daily_summary', 'Send admins and reception a summary of the day at 8 pm'],
  ['failed_alert', 'Alert admins and reception when emails to patients fail'],
]
type Run = (fn: () => Promise<unknown>, ok: string) => Promise<boolean>

const when = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })

/** A clinic admin's view of messages: delivery, announcements and wording. */
export function Messages() {
  const { clinicId, select, error } = useClinic()
  return (
    <>
      <h1>Messages</h1>
      {error && <Alert kind="error">{error}</Alert>}
      {select}
      {clinicId && <ForClinic key={clinicId} clinicId={clinicId} />}
    </>
  )
}

function ForClinic({ clinicId }: { clinicId: string }) {
  const [status, setStatus] = useState('failed')
  const log = useLoad<Row[]>(`/notifications?clinic_id=${clinicId}${status && `&status=${status}`}`)
  const templates = useLoad<Template[]>(`/notification-templates?clinic_id=${clinicId}`)
  const settings = useLoad<Settings>(`/notification-settings?clinic_id=${clinicId}`)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const run: Run = async (fn, ok) => {
    setErr(''); setMsg('')
    try { await fn(); setMsg(ok); log.reload(); templates.reload(); settings.reload(); return true } catch (x) { setErr((x as Error).message); return false }
  }
  const problem = err || log.error || templates.error || settings.error

  return (
    <>
      {msg && <Alert kind="success">{msg}</Alert>}
      {problem && <Alert kind="error">{problem}</Alert>}

      <h2>Email delivery</h2>
      <p><label htmlFor="ms-status">Show </label>
        <select id="ms-status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="failed">Failed</option>
          <option value="pending">Waiting to be sent</option>
          <option value="sent">Sent</option>
          <option value="cancelled">Cancelled</option>
          <option value="">All</option>
        </select> <Button variant="secondary" onClick={log.reload}>Refresh</Button></p>
      {log.loading && !log.data ? <Loading /> : (
        <Table rows={log.data ?? []} rowKey={(r) => r.id} empty="Nothing here" columns={[
          { header: 'When', cell: (r) => when(r.created_at) },
          { header: 'To', cell: (r) => <>{r.patient_name}<br /><small>{r.destination}</small></> },
          { header: 'About', cell: (r) => r.event.replaceAll('_', ' ') },
          { header: 'Status', cell: (r) => <>{r.status}{r.last_error && <><br /><small>{r.last_error} (tried {r.attempts}×)</small></>}</> },
          { header: 'Action', cell: (r) => (r.status === 'failed' ? <Button variant="secondary" onClick={() => run(() => post(`/notifications/${r.id}/retry`, {}), 'Queued again.')}>Send again</Button> : '—') },
        ]} />
      )}

      <Announcement clinicId={clinicId} run={run} />

      <h2>Settings</h2>
      {settings.data && SWITCHES.map(([key, label]) => (
        <p key={key}><label><input type="checkbox" checked={settings.data![key]} onChange={(e) => run(() => put('/notification-settings', { clinic_id: clinicId, [key]: e.target.checked }), 'Settings saved.')} /> {label}</label></p>
      ))}

      <h2>Wording</h2>
      <p>Words in braces are filled in when the message is sent.</p>
      {templates.data?.map((t) => <Editor key={`${t.event}-${t.subject}-${t.body}`} clinicId={clinicId} template={t} run={run} />)}
    </>
  )
}

function Announcement({ clinicId, run }: { clinicId: string; run: Run }) {
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [key, setKey] = useState(newKey) // a repeated submit sends nothing new
  const send = async (e: FormEvent) => {
    e.preventDefault()
    const ok = await run(() => post('/announcements', { clinic_id: clinicId, subject, body, idempotency_key: key }), 'Announcement queued for this clinic’s patients.')
    if (ok) { setSubject(''); setBody(''); setKey(newKey()) }
  }
  return (
    <form onSubmit={send} className="card" aria-label="Announcement" style={{ margin: '1rem 0' }}>
      <h2>Announcement</h2>
      <FormField id="an-subject" label="Subject" value={subject} minLength={3} maxLength={200} onChange={(e) => setSubject(e.target.value)} required />
      <label htmlFor="an-body">Message</label>
      <textarea id="an-body" rows={4} value={body} minLength={10} maxLength={2000} onChange={(e) => setBody(e.target.value)} required style={{ display: 'block', width: '100%', marginBottom: '.75rem' }} />
      <p><small>Goes once to each patient family registered here. Do not include medical details.</small></p>
      <Button type="submit">Send to all patients</Button>
    </form>
  )
}

function Editor({ clinicId, template: t, run }: { clinicId: string; template: Template; run: Run }) {
  const [subject, setSubject] = useState(t.subject)
  const [body, setBody] = useState(t.body)
  const save = (e: FormEvent) => {
    e.preventDefault()
    run(() => put(`/notification-templates/${t.event}`, { clinic_id: clinicId, subject, body }), 'Wording saved.')
  }
  return (
    <details style={{ marginBottom: '.5rem' }}>
      <summary>{t.label}{t.custom && ' (your wording)'}</summary>
      <form onSubmit={save}>
        <FormField id={`s-${t.event}`} label="Subject" value={subject} minLength={3} maxLength={200} onChange={(e) => setSubject(e.target.value)} required />
        <label htmlFor={`b-${t.event}`}>Message</label>
        <textarea id={`b-${t.event}`} rows={3} value={body} minLength={10} maxLength={2000} onChange={(e) => setBody(e.target.value)} required style={{ display: 'block', width: '100%' }} />
        <p><small>You can use: {t.fields.map((f) => `{${f}}`).join(' ')}</small></p>
        <Button type="submit">Save</Button>{' '}
        {t.custom && <Button type="button" variant="secondary" onClick={() => run(() => del(`/notification-templates/${t.event}?clinic_id=${clinicId}`), 'Built-in wording restored.')}>Use the built-in wording</Button>}
      </form>
    </details>
  )
}
