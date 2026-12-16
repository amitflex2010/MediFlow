import { Link, useParams } from 'react-router-dom'
import { Alert, Button, Loading, Table } from '../components/ui'
import { post } from '../lib/api'
import { useLoad } from '../lib/useLoad'
import { useState } from 'react'

interface Source { type: string; label: string; clinic_id: string | null; organisation: string | null }
interface Entry { id: string; kind: string; occurred_at: string; title: string; summary: string | null; source: Source; author: { name: string | null }; via_consent: boolean }
interface Section { key: string; title: string; available: boolean; note: string | null; entries: Entry[] }
interface ChartData {
  patient: { name: string; patient_number: string; clinic_patient_number: string; age: number; gender: string; date_of_birth: string; blood_group: string | null; is_minor: boolean; mobile: string | null; mobile_verified: boolean; registered_at: string; registration_source: string }
  appointment: { id: string; reference: string; status: string; start_at: string; timezone: string; consultation_type: string; reason: string | null; symptoms: string | null; clinic_name: string; doctor_name: string; queue_number: number | null; queue_state: string | null; arrival: string | null; waiting_position: number | null } | null
  alerts: { kind: string; text: string; source: Source; recorded_at: string | null }[]
  self_reported: { height_cm: number | null; weight_kg: number | null; known_allergies: string | null; chronic_conditions: string | null; recorded_at: string }
  sections: Section[]
  cross_clinic: { consent_active: boolean; expires_at: string | null; note: string }
}

const human = (s: string) => s.replaceAll('_', ' ')
const when = (iso: string, tz?: string) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short', timeZone: tz })

/** Patient chart opened from an appointment. Every record shows where it came from and who wrote it. */
export function Chart() {
  const { id } = useParams()
  const c = useLoad<ChartData>(`/appointments/${id}/chart`)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  if (c.loading && !c.data) return <Loading />
  if (c.error) return <><p><Link to="/workspace">← My day</Link></p><Alert kind="error">{c.error}</Alert></>
  const d = c.data
  if (!d) return null
  const a = d.appointment
  const move = async (status: string) => {
    setErr(''); setMsg('')
    try { await post(`/appointments/${a?.id}/status`, { status }); setMsg(`Appointment: ${human(status)}.`); c.reload() } catch (x) { setErr((x as Error).message) }
  }
  return (
    <>
      <p><Link to="/workspace">← My day</Link>{a && <> · <Link to={`/workspace/${a.id}/timeline`}>Timeline</Link> · <Link to={`/workspace/${a.id}/trends`}>Trends</Link></>}</p>
      <h1>{d.patient.name}</h1>
      <p>{d.patient.age} y · {d.patient.gender}{d.patient.blood_group ? ` · ${d.patient.blood_group}` : ''} · Patient no. {d.patient.clinic_patient_number} ({d.patient.patient_number}) · {d.patient.mobile ?? 'no mobile'}{d.patient.mobile && !d.patient.mobile_verified ? ' (not verified)' : ''}</p>
      {msg && <Alert kind="success">{msg}</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      {d.alerts.length > 0 && (
        <section aria-label="Alerts">
          <h2>Alerts</h2>
          <ul>{d.alerts.map((x, i) => <li key={i}><strong>{x.kind === 'allergy' ? 'Allergy' : x.kind === 'condition' ? 'Condition' : 'Note'}:</strong> {x.text} <small>({x.source.label}{x.recorded_at ? `, ${when(x.recorded_at)}` : ''})</small></li>)}</ul>
        </section>
      )}
      {a && (
        <section aria-label="This appointment">
          <h2>This appointment</h2>
          <p>{a.reference} · {human(a.status)} · {when(a.start_at, a.timezone)} · {a.clinic_name} · {human(a.consultation_type)}</p>
          {a.reason && <p>Reason: {a.reason}</p>}
          {a.symptoms && <p>Symptoms: {a.symptoms}</p>}
          {a.queue_number && <p>Queue #{a.queue_number}{a.waiting_position ? ` · position ${a.waiting_position}` : ''}{a.arrival && a.arrival !== 'on_time' ? ` · arrived ${a.arrival}` : ''}</p>}
          {['checked_in', 'waiting'].includes(a.status) && <Button onClick={() => move('in_consultation')}>Start consultation</Button>}
          {a.status === 'in_consultation' && <Link to={`/workspace/${a.id}/consult`}>Open consultation</Link>}{' '}
          <Link to={`/workspace/${a.id}/labs`}>Tests and reports</Link>
        </section>
      )}
      <section aria-label="Self-reported health"><h2>Reported by the patient</h2>
        <p>Height: {d.self_reported.height_cm ?? '—'} cm · Weight: {d.self_reported.weight_kg ?? '—'} kg · Allergies: {d.self_reported.known_allergies ?? 'none stated'} · Conditions: {d.self_reported.chronic_conditions ?? 'none stated'}</p>
        <small>Self-reported on {when(d.self_reported.recorded_at)}; not verified by a clinician.</small>
      </section>
      <Alert kind="info">{d.cross_clinic.note}{d.cross_clinic.consent_active && d.cross_clinic.expires_at ? ` Consent ends ${when(d.cross_clinic.expires_at)}.` : ''}</Alert>
      {d.sections.map((s) => (
        <section key={s.key} aria-label={s.title}>
          <h2>{s.title}</h2>
          {s.available && s.note && <p><em>{s.note}</em></p>}
          {!s.available ? <p>{s.note}</p> : (
            <Table rows={s.entries} rowKey={(e) => e.id} empty="Nothing on record" columns={[
              { header: 'Date', cell: (e) => when(e.occurred_at) },
              { header: 'Record', cell: (e) => <>{e.title}{e.summary ? ` — ${e.summary}` : ''}</> },
              { header: 'Source', cell: (e) => <>{e.source.label}{e.source.organisation ? ` (${e.source.organisation})` : ''}{e.via_consent && <strong> · shared with consent</strong>}</> },
              { header: 'Author', cell: (e) => e.author.name ?? '—' },
            ]} />
          )}
        </section>
      ))}
    </>
  )
}
