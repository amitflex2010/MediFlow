import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Icon, type IconName } from '../components/icons'
import { Alert, Button, buttonClass, Loading, Status, Table } from '../components/ui'
import { ReasonDialog } from '../components/ReasonDialog'
import { post } from '../lib/api'
import { useLoad } from '../lib/useLoad'
import { useRefresh } from '../lib/useRefresh'
import type { Appt } from './Appointments'

interface DoctorDay { doctor_id: string; doctor_name: string; clinic_name: string; counts: Record<string, number>; queue_length: number; appointments: Appt[] }
interface Dash { day: string; totals: Record<string, number>; walk_ins: number; average_wait_minutes: number | null; upcoming: Appt[]; doctors: DoctorDay[] }

const TILES: [string, string][] = [['total', 'Today'], ['confirmed', 'Expected'], ['checked_in', 'Checked in'], ['waiting', 'Waiting'], ['in_consultation', 'With doctor'], ['completed', 'Completed'], ['cancelled', 'Cancelled'], ['no_show', 'No-show']]
const TILE_ICON: Record<string, IconName> = { total: 'calendar', confirmed: 'clock', checked_in: 'signin', waiting: 'queue', in_consultation: 'doctor', completed: 'tick', cancelled: 'x', no_show: 'signout' }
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
  const [only, setOnly] = useState('') // the status the lists are narrowed to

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
  const inView = (a: Appt) => !only || a.status === only
  const actions = (a: Appt) => shown(a).map((s) => <Button key={s} variant="secondary" onClick={() => click(a, s)}>{label(a, s)}</Button>)
  return (
    <>
      <div className="page-head">
        <h1>Front desk {data ? `— ${data.day}` : ''}</h1>
        <p className="actions">
          <Link className={buttonClass()} to="/appointments/new"><Icon name="add" />Book / walk-in</Link>
          <Link className={buttonClass('secondary')} to="/queue">Queue</Link>
          <Link className={buttonClass('secondary')} to="/patients">Patients</Link>
          <Link className={buttonClass('secondary')} to="/appointments">All appointments</Link>
        </p>
      </div>
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || d.error) && <Alert kind="error">{err || d.error}</Alert>}
      {data && (
        <>
          <ul className="counts" aria-label="Show appointments by status">
            {TILES.map(([k, label]) => (
              <li key={k}>
                <button type="button" className="count" aria-pressed={k === 'total' ? !only : only === k} onClick={() => setOnly(k === 'total' || only === k ? '' : k)}>
                  <span className={`count-icon ${k}`}><Icon name={TILE_ICON[k]} size={20} /></span>
                  <b>{data.totals[k] ?? 0}</b>{label}
                </button>
              </li>
            ))}
          </ul>
          <p className="muted">{data.walk_ins} walk-in(s) today{data.average_wait_minutes != null ? ` · average wait ${data.average_wait_minutes} min` : ''}</p>
          <h2>Coming up</h2>
          <Table rows={data.upcoming.filter(inView)} rowKey={(a) => a.id} empty="Nobody else expected" columns={[
            { header: 'Time', cell: hhmm }, { header: 'Patient', cell: (a) => <strong>{a.patient_name}</strong> }, { header: 'Doctor', cell: (a) => a.doctor_name },
            { header: 'Status', cell: (a) => <Status value={a.status} /> },
            { header: 'Actions', cell: actions },
          ]} />
          {data.doctors.map((doc) => (
            <section key={doc.doctor_id + doc.clinic_name} aria-label={`Day for ${doc.doctor_name}`}>
              <h2>{doc.doctor_name} <small className="muted" style={{ fontWeight: 'normal' }}>({doc.clinic_name}) · {Object.entries(doc.counts).map(([k, v]) => `${v} ${human(k)}`).join(', ')}</small></h2>
              <Table rows={doc.appointments.filter(inView)} rowKey={(a) => a.id} empty={only ? `None ${human(only)}` : undefined} columns={[
                { header: 'Time', cell: hhmm }, { header: 'Patient', cell: (a) => <strong>{a.patient_name}</strong> },
                { header: 'Status', cell: (a) => <><Status value={a.status} />{a.queue_number ? ` #${a.queue_number}` : ''}{a.arrival && a.arrival !== 'on_time' ? ` · ${a.arrival}` : ''}</> },
                { header: 'Actions', cell: actions },
              ]} />
            </section>
          ))}
        </>
      )}
      {ask && <ReasonDialog title={ask.status === 'cancelled' ? 'Cancel appointment' : 'Undo check-in'} onClose={() => setAsk(null)} onSubmit={(r) => move(ask.appt, ask.status, r)} />}
    </>
  )
}
