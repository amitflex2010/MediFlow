import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Icon, type IconName } from '../components/icons'
import { Card, DateTile } from '../components/portal'
import { ProfileSelect, type Profile } from '../components/ProfileSelect'
import { Alert, Loading, Status } from '../components/ui'
import { useAuth } from '../lib/auth'
import { formatDay } from '../lib/dates'
import { useLoad } from '../lib/useLoad'

interface Appt { id: string; reference: string; status: string; start_at: string; timezone: string; doctor_name: string; clinic_name: string }
interface Rec { id: string; title: string; at: string; clinic_name: string }
interface Dashboard {
  records_open: boolean; upcoming: Appt[]; recent: Appt[]; actions: { text: string; link: string }[]
  follow_ups: { due: string; note: string | null; doctor_name: string; clinic_name: string }[]; prescriptions: Rec[]; reports: Rec[]
}

const day = (iso: string) => new Date(iso).toLocaleDateString([], { dateStyle: 'medium' })
const time = (a: Appt) => new Date(a.start_at).toLocaleTimeString([], { timeStyle: 'short', timeZone: a.timezone })
const SHORTCUTS: [string, string, IconName][] = [['/book', 'Book appointment', 'add'], ['/my/prescriptions', 'My prescriptions', 'pill'], ['/my/reports', 'My reports', 'file'], ['/my/bills', 'My bills', 'bill']]

/** The patient's starting page, for one family member at a time. */
export function PatientHome() {
  const { me } = useAuth()
  const profiles = useLoad<Profile[]>('/me/patients')
  const [pick, setPick] = useState('')
  const pid = pick || profiles.data?.[0]?.id || ''
  const first = me?.full_name.split(' ')[0] ?? ''
  return (
    <>
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          {(profiles.data?.length ?? 0) > 1 && <ProfileSelect profiles={profiles.data!} value={pid} onChange={setPick} />}
          {pid && <Overview key={pid} pid={pid} name={first} />}
        </>
      )}
    </>
  )
}

function Appointments({ title, rows, empty }: { title: string; rows: Appt[]; empty: string }) {
  return (
    <Card title={title} icon="calendar" action={<Link to="/my/appointments">All appointments</Link>}>
      {rows.length === 0 ? <p className="muted">{empty}</p> : (
        <ul className="rows">
          {rows.map((a) => (
            <li key={a.id}>
              <DateTile iso={a.start_at} timeZone={a.timezone} />
              <span className="row-main"><strong>{a.doctor_name}</strong><small>{time(a)} · {a.clinic_name} · {a.reference}</small></span>
              <Status value={a.status} />
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function Records({ title, icon, rows, to, empty }: { title: string; icon: IconName; rows: Rec[]; to: string; empty: string }) {
  return (
    <Card title={title} icon={icon} action={<Link to={to}>View all</Link>}>
      {rows.length === 0 ? <p className="muted">{empty}</p> : (
        <ul className="rows">{rows.map((r) => <li key={r.id}><span className="row-main"><strong>{r.title}</strong><small>{day(r.at)} · {r.clinic_name}</small></span></li>)}</ul>
      )}
    </Card>
  )
}

function Overview({ pid, name }: { pid: string; name: string }) {
  const d = useLoad<Dashboard>(`/me/patients/${pid}/dashboard`)
  const x = d.data
  const next = x?.upcoming[0]
  return (
    <>
      <div className="hello">
        <div>
          <h1>Hello, {name}</h1>
          <p>Your appointments, prescriptions, reports and bills in one place.</p>
          <Link className="btn-light" to="/book"><Icon name="add" />Find a doctor and book</Link>
        </div>
        {x && (
          <div className="next">
            {next ? (
              <>
                <DateTile iso={next.start_at} timeZone={next.timezone} />
                <div><p className="muted">Next appointment</p><p><strong>{next.doctor_name}</strong></p><p className="muted">{time(next)} · {next.clinic_name}</p></div>
              </>
            ) : <div><p><strong>No upcoming appointment</strong></p><p className="muted">Book one when you need it.</p></div>}
          </div>
        )}
      </div>
      <ul className="shortcuts" style={{ marginBottom: '1rem' }}>
        {SHORTCUTS.map(([to, label, icon]) => <li key={to}><Link to={to}><span><Icon name={icon} size={22} /></span>{label}</Link></li>)}
      </ul>
      {d.error && <Alert kind="error">{d.error}</Alert>}
      {!x && !d.error && <Loading />}
      {x && !x.records_open && <Alert kind="info">This person is now an adult, so their medical records are no longer shown here. You can still book for them.</Alert>}
      {x && (
        <div className="split">
          <div className="stack">
            <Appointments title="Upcoming appointments" rows={x.upcoming} empty="Nothing booked." />
            <Appointments title="Recent appointments" rows={x.recent} empty="No past appointments." />
          </div>
          <div className="stack">
            <Card title="To do" icon="check">
              {x.actions.length === 0 ? <p className="muted">Nothing pending.</p> : (
                <ul className="rows">{x.actions.map((a) => <li key={a.text}><Link className="row-main" to={a.link}>{a.text}</Link><Icon name="right" size={16} /></li>)}</ul>
              )}
            </Card>
            {x.follow_ups.length > 0 && (
              <Card title="Follow-ups to book" icon="clock" action={<Link to="/book">Book</Link>}>
                <ul className="rows">{x.follow_ups.map((f, i) => <li key={i}><span className="row-main">On or after <strong>{formatDay(f.due.slice(0, 10), { dateStyle: 'medium' })}</strong><small>{f.doctor_name}, {f.clinic_name}{f.note ? ` · ${f.note}` : ''}</small></span></li>)}</ul>
              </Card>
            )}
            {x.records_open && <Records title="Recent prescriptions" icon="pill" rows={x.prescriptions} to="/my/prescriptions" empty="No prescriptions yet." />}
            {x.records_open && <Records title="Recent reports" icon="file" rows={x.reports} to="/my/reports" empty="No reports yet." />}
          </div>
        </div>
      )}
    </>
  )
}
