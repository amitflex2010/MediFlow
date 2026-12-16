import { useState } from 'react'
import { Link } from 'react-router-dom'
import { DateInput } from '../components/DateInput'
import { Alert, Button, Loading, Table } from '../components/ui'
import { ReasonDialog } from '../components/ReasonDialog'
import { post } from '../lib/api'
import { useLoad } from '../lib/useLoad'
import { useRefresh } from '../lib/useRefresh'

export interface DoctorAppt {
  id: string; reference: string; status: string; start_at: string; end_at: string; timezone: string
  clinic_id: string; clinic_name: string; patient_id: string; patient_name: string; consultation_type: string
  reason: string | null; queue_number: number | null; queue_state: string | null; priority: boolean
  arrival: string | null; chart_available: boolean; actions: string[]
}
interface Dash { day: string; totals: Record<string, number>; appointments: DoctorAppt[]; in_consultation: DoctorAppt[]; waiting: DoctorAppt[]; upcoming: DoctorAppt[] }
interface ClinicRow { id: string; name: string }

const STATUSES = ['confirmed', 'checked_in', 'waiting', 'in_consultation', 'completed', 'cancelled', 'no_show']
const TILES: [string, string][] = [['total', 'Today'], ['checked_in', 'Checked in'], ['waiting', 'Waiting'], ['in_consultation', 'In consultation'], ['completed', 'Completed'], ['cancelled', 'Cancelled'], ['no_show', 'No-show']]
const human = (s: string) => s.replaceAll('_', ' ')
const hhmm = (a: DoctorAppt) => new Date(a.start_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', timeZone: a.timezone })
const dateTime = (a: DoctorAppt) => new Date(a.start_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short', timeZone: a.timezone })
const LABEL: Record<string, string> = { in_consultation: 'Start consultation', completed: 'Complete', no_show: 'Record no-show' }

/** The doctor's working day: who is in the room, who is waiting, and what is still to come. */
export function Workspace() {
  const [clinic, setClinic] = useState('')
  const [day, setDay] = useState('')
  const [filter, setFilter] = useState('')
  const qs = new URLSearchParams()
  if (clinic) qs.set('clinic_id', clinic)
  if (day) qs.set('day', day)
  if (filter) qs.set('status', filter)
  const dash = useLoad<Dash>(`/doctor/dashboard${qs.size ? `?${qs}` : ''}`)
  const clinics = useLoad<ClinicRow[]>('/clinics')
  useRefresh(dash.reload)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [ask, setAsk] = useState<DoctorAppt | null>(null)

  const move = async (a: DoctorAppt, status: string, reason?: string) => {
    setErr(''); setMsg('')
    try { await post(`/appointments/${a.id}/status`, { status, reason }); setMsg(`${a.patient_name}: ${human(status)}.`); setAsk(null); dash.reload() }
    catch (x) { setErr((x as Error).message) }
  }
  const click = (a: DoctorAppt, s: string) => (s === 'no_show' ? setAsk(a) : move(a, s))
  const buttons = (a: DoctorAppt) => (
    <>
      {a.chart_available && <Link to={`/workspace/${a.id}`}>Open chart</Link>}{' '}
      {a.status === 'in_consultation' && <Link to={`/workspace/${a.id}/consult`}>Open consultation</Link>}{' '}
      {a.actions.filter((s) => s in LABEL).map((s) => <Button key={s} variant="secondary" onClick={() => click(a, s)}>{LABEL[s]}</Button>)}
    </>
  )
  const card = (a: DoctorAppt) => `${a.queue_number ? `#${a.queue_number} ` : ''}${a.patient_name} · ${hhmm(a)}${a.arrival && a.arrival !== 'on_time' ? ` (${a.arrival})` : ''}`

  if (dash.loading && !dash.data) return <Loading />
  const d = dash.data
  return (
    <>
      <h1>My day {d ? `— ${d.day}` : ''}</h1>
      <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', alignItems: 'end', marginBottom: '1rem' }}>
        <div><label htmlFor="f-clinic">Clinic</label><br />
          <select id="f-clinic" value={clinic} onChange={(e) => setClinic(e.target.value)}>
            <option value="">All my clinics</option>{clinics.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select></div>
        <div><label htmlFor="f-day">Date</label><br /><DateInput id="f-day" value={day} onChange={(e) => setDay(e.target.value)} /></div>
        <div><label htmlFor="f-status">Status</label><br />
          <select id="f-status" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">Any</option>{STATUSES.map((s) => <option key={s} value={s}>{human(s)}</option>)}
          </select></div>
        <Link to="/queue">Open queue</Link>
      </div>
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || dash.error) && <Alert kind="error">{err || dash.error}</Alert>}
      {d && (
        <>
          <ul style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', listStyle: 'none', padding: 0 }}>
            {TILES.map(([k, label]) => (
              <li key={k} style={{ background: 'white', border: '1px solid #ddd', borderRadius: 8, padding: '.6rem 1rem', minWidth: 90 }}>
                <div style={{ fontSize: '1.6rem', fontWeight: 700 }}>{d.totals[k] ?? 0}</div><div>{label}</div>
              </li>
            ))}
          </ul>
          {d.in_consultation.length > 0 && (
            <section aria-label="In consultation"><h2>In consultation</h2>
              <Table rows={d.in_consultation} rowKey={(a) => a.id} columns={[{ header: 'Patient', cell: (a) => card(a) }, { header: 'Clinic', cell: (a) => a.clinic_name }, { header: 'Actions', cell: buttons }]} />
            </section>
          )}
          <section aria-label="Waiting"><h2>Waiting ({d.waiting.length})</h2>
            <Table rows={d.waiting} rowKey={(a) => a.id} empty="Nobody is waiting" columns={[
              { header: 'Patient', cell: (a) => <>{card(a)}{a.priority && <strong> ★ priority</strong>}</> }, { header: 'Clinic', cell: (a) => a.clinic_name },
              { header: 'Reason', cell: (a) => a.reason ?? '—' }, { header: 'Actions', cell: buttons }]} />
          </section>
          <section aria-label="All appointments"><h2>{filter ? human(filter) : 'All appointments'}</h2>
            <Table rows={d.appointments} rowKey={(a) => a.id} empty="No appointments" columns={[
              { header: 'Time', cell: hhmm }, { header: 'Patient', cell: (a) => a.patient_name }, { header: 'Clinic', cell: (a) => a.clinic_name },
              { header: 'Status', cell: (a) => human(a.status) }, { header: 'Actions', cell: buttons }]} />
          </section>
          <section aria-label="Upcoming"><h2>Coming up</h2>
            <Table rows={d.upcoming} rowKey={(a) => a.id} empty="Nothing booked ahead" columns={[
              { header: 'When', cell: dateTime }, { header: 'Patient', cell: (a) => a.patient_name }, { header: 'Clinic', cell: (a) => a.clinic_name }, { header: 'Status', cell: (a) => human(a.status) }]} />
          </section>
        </>
      )}
      {ask && <ReasonDialog title={`Record no-show: ${ask.patient_name}`} onClose={() => setAsk(null)} onSubmit={(r) => move(ask, 'no_show', r)} />}
    </>
  )
}
