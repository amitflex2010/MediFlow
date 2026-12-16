import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ProfileSelect, type Profile } from '../components/ProfileSelect'
import { Alert, Loading, Status } from '../components/ui'
import { useLoad } from '../lib/useLoad'

interface Appt { id: string; reference: string; status: string; start_at: string; timezone: string; doctor_name: string; clinic_name: string }
interface Rec { id: string; title: string; at: string; clinic_name: string }
interface Dashboard {
  records_open: boolean; upcoming: Appt[]; recent: Appt[]; actions: { text: string; link: string }[]
  follow_ups: { due: string; note: string | null; doctor_name: string; clinic_name: string }[]; prescriptions: Rec[]; reports: Rec[]
}

const day = (iso: string) => new Date(iso).toLocaleDateString([], { dateStyle: 'medium' })
const when = (a: Appt) => new Date(a.start_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short', timeZone: a.timezone })

/** The patient's starting page, for one family member at a time. */
export function PatientHome() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [pick, setPick] = useState('')
  const pid = pick || profiles.data?.[0]?.id || ''
  return (
    <>
      <h1>Home</h1>
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <ProfileSelect profiles={profiles.data ?? []} value={pid} onChange={setPick} />
          <p><Link to="/book">Find a doctor and book</Link> · <Link to="/my/profiles">Family profiles</Link></p>
          {pid && <Overview key={pid} pid={pid} />}
        </>
      )}
    </>
  )
}

function Appointments({ title, rows, empty }: { title: string; rows: Appt[]; empty: string }) {
  return (
    <section className="card" aria-label={title}>
      <h2>{title}</h2>
      {rows.length === 0 ? <p>{empty}</p> : <ul>{rows.map((a) => <li key={a.id}><strong>{when(a)}</strong><br />{a.doctor_name}, {a.clinic_name} · <Status value={a.status} /> · {a.reference}</li>)}</ul>}
      <Link to="/my/appointments">All appointments</Link>
    </section>
  )
}

function Records({ title, rows, to, empty }: { title: string; rows: Rec[]; to: string; empty: string }) {
  return (
    <section className="card" aria-label={title}>
      <h2>{title}</h2>
      {rows.length === 0 ? <p>{empty}</p> : <ul>{rows.map((r) => <li key={r.id}>{r.title}<br /><small>{day(r.at)} · {r.clinic_name}</small></li>)}</ul>}
      <Link to={to}>View all</Link>
    </section>
  )
}

function Overview({ pid }: { pid: string }) {
  const d = useLoad<Dashboard>(`/me/patients/${pid}/dashboard`)
  if (d.error) return <Alert kind="error">{d.error}</Alert>
  if (!d.data) return <Loading />
  const x = d.data
  return (
    <>
      {!x.records_open && <Alert kind="info">This person is now an adult, so their medical records are no longer shown here. You can still book for them.</Alert>}
      <div className="cards">
        <Appointments title="Upcoming appointments" rows={x.upcoming} empty="Nothing booked." />
        <section className="card" aria-label="Pending actions">
          <h2>To do</h2>
          {x.actions.length === 0 ? <p>Nothing pending.</p> : <ul>{x.actions.map((a) => <li key={a.text}><Link to={a.link}>{a.text}</Link></li>)}</ul>}
        </section>
        {x.follow_ups.length > 0 && (
          <section className="card" aria-label="Follow-up reminders">
            <h2>Follow-ups to book</h2>
            <ul>{x.follow_ups.map((f, i) => <li key={i}>On or after <strong>{day(f.due)}</strong> with {f.doctor_name}, {f.clinic_name}{f.note ? ` — ${f.note}` : ''}</li>)}</ul>
            <Link to="/book">Book</Link>
          </section>
        )}
        <Appointments title="Recent appointments" rows={x.recent} empty="No past appointments." />
        {x.records_open && <Records title="Recent prescriptions" rows={x.prescriptions} to="/my/prescriptions" empty="No prescriptions yet." />}
        {x.records_open && <Records title="Recent reports" rows={x.reports} to="/my/reports" empty="No reports yet." />}
      </div>
    </>
  )
}
