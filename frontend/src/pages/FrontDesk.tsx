import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Button, Loading, Table } from '../components/ui'
import { ReasonDialog } from '../components/ReasonDialog'
import { post } from '../lib/api'
import { useLoad } from '../lib/useLoad'
import { useRefresh } from '../lib/useRefresh'
import type { Appt } from './Appointments'

interface DoctorDay { doctor_id: string; doctor_name: string; clinic_name: string; counts: Record<string, number>; queue_length: number; appointments: Appt[] }
interface Dash { day: string; totals: Record<string, number>; walk_ins: number; average_wait_minutes: number | null; upcoming: Appt[]; doctors: DoctorDay[] }

const TILES: [string, string][] = [['total', 'Today'], ['confirmed', 'Expected'], ['checked_in', 'Checked in'], ['waiting', 'Waiting'], ['in_consultation', 'With doctor'], ['completed', 'Completed'], ['cancelled', 'Cancelled'], ['no_show', 'No-show']]
const human = (s: string) => s.replaceAll('_', ' ')
const hhmm = (a: Appt) => new Date(a.start_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', timeZone: a.timezone })
const LABEL: Record<string, string> = { checked_in: 'Check in', waiting: 'To waiting', no_show: 'No show', cancelled: 'Cancel', confirmed: 'Confirm' }

/** Front-desk home: today's numbers, who is expected, and the doctor-wise day. */
export function FrontDesk() {
  const d = useLoad<Dash>('/front-desk/dashboard')
  useRefresh(d.reload, 30000)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [ask, setAsk] = useState<{ appt: Appt; status: string } | null>(null)

  const move = async (a: Appt, status: string, reason?: string) => {
    setErr(''); setMsg('')
    try {
      await post(status === 'cancelled' ? `/appointments/${a.id}/cancel` : `/appointments/${a.id}/status`, status === 'cancelled' ? { reason } : { status, reason })
      setMsg(`${a.patient_name}: ${human(status)}.`); setAsk(null); d.reload()
    } catch (x) { setErr((x as Error).message) }
  }
  const click = (a: Appt, s: string) => {
    if (s === 'reschedule' || ['call', 'uncall', 'prioritize', 'deprioritize'].includes(s)) return
    if (s === 'cancelled' || (s === 'confirmed' && ['checked_in', 'waiting'].includes(a.status))) setAsk({ appt: a, status: s })
    else move(a, s)
  }
  const label = (a: Appt, s: string) => (s === 'confirmed' && ['checked_in', 'waiting'].includes(a.status) ? 'Undo check-in' : LABEL[s] ?? human(s))
  const shown = (a: Appt) => a.actions.filter((s) => ['checked_in', 'waiting', 'no_show', 'cancelled', 'confirmed'].includes(s))

  if (d.loading && !d.data) return <Loading />
  const data = d.data
  return (
    <>
      <h1>Front desk {data ? `— ${data.day}` : ''}</h1>
      <p><Link to="/queue">Queue</Link> · <Link to="/appointments/new">Book / walk-in</Link> · <Link to="/patients">Patients</Link> · <Link to="/appointments">All appointments</Link></p>
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || d.error) && <Alert kind="error">{err || d.error}</Alert>}
      {data && (
        <>
          <ul style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', listStyle: 'none', padding: 0 }}>
            {TILES.map(([k, label]) => (
              <li key={k} style={{ background: 'white', border: '1px solid #ddd', borderRadius: 8, padding: '.6rem 1rem', minWidth: 90 }}>
                <div style={{ fontSize: '1.6rem', fontWeight: 700 }}>{data.totals[k] ?? 0}</div><div>{label}</div>
              </li>
            ))}
          </ul>
          <p>{data.walk_ins} walk-in(s) today{data.average_wait_minutes != null ? ` · average wait ${data.average_wait_minutes} min` : ''}</p>
          <h2>Coming up</h2>
          <Table rows={data.upcoming} rowKey={(a) => a.id} empty="Nobody else expected" columns={[
            { header: 'Time', cell: hhmm }, { header: 'Patient', cell: (a) => a.patient_name }, { header: 'Doctor', cell: (a) => a.doctor_name },
            { header: 'Status', cell: (a) => human(a.status) },
            { header: 'Actions', cell: (a) => shown(a).map((s) => <Button key={s} variant="secondary" onClick={() => click(a, s)}>{label(a, s)}</Button>) },
          ]} />
          {data.doctors.map((doc) => (
            <section key={doc.doctor_id + doc.clinic_name} aria-label={`Day for ${doc.doctor_name}`}>
              <h2>{doc.doctor_name} <small style={{ fontWeight: 'normal' }}>({doc.clinic_name}) · {Object.entries(doc.counts).map(([k, v]) => `${v} ${human(k)}`).join(', ')}</small></h2>
              <Table rows={doc.appointments} rowKey={(a) => a.id} columns={[
                { header: 'Time', cell: hhmm }, { header: 'Patient', cell: (a) => a.patient_name },
                { header: 'Status', cell: (a) => <>{human(a.status)}{a.queue_number ? ` (#${a.queue_number})` : ''}{a.arrival && a.arrival !== 'on_time' ? ` · ${a.arrival}` : ''}</> },
                { header: 'Actions', cell: (a) => shown(a).map((s) => <Button key={s} variant="secondary" onClick={() => click(a, s)}>{label(a, s)}</Button>) },
              ]} />
            </section>
          ))}
        </>
      )}
      {ask && <ReasonDialog title={ask.status === 'cancelled' ? 'Cancel appointment' : 'Undo check-in'} onClose={() => setAsk(null)} onSubmit={(r) => move(ask.appt, ask.status, r)} />}
    </>
  )
}
