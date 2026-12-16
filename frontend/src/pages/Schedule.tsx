import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Alert, Button, FormField, Loading, Table } from '../components/ui'
import { del, patch, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { localToday } from '../lib/dates'
import { useLoad } from '../lib/useLoad'

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

interface Sched {
  id: string; clinic_id: string; day_of_week: number; start: string; end: string
  slot_duration_minutes: number | null; buffer_minutes: number; consultation_types: string[]
  breaks: { start: string; end: string }[]; effective_from: string; effective_to: string | null; status: string
}
interface Exc { id: string; kind: string; clinic_id: string | null; start_date: string; end_date: string; start: string | null; end: string | null; reason: string | null }
interface Doctor { id: string; full_name: string; clinics: { clinic_id: string; status: string }[] }
interface Clinic { id: string; name: string }
interface Slots { timezone: string; slots: { start_at: string; local_date: string; local_start: string }[] }

const today = localToday

/** selfMode: the signed-in doctor's own schedule; otherwise /doctors/:id/schedule. */
export function Schedule({ selfMode = false }: { selfMode?: boolean }) {
  const params = useParams()
  const { can } = useAuth()
  const me = useLoad<Doctor>('/me/doctor-profile', selfMode)
  const other = useLoad<Doctor>(`/doctors/${params.id}`, !selfMode)
  const doctor = selfMode ? me.data : other.data
  const id = doctor?.id
  const clinics = useLoad<Clinic[]>('/clinics')
  const schedules = useLoad<Sched[]>(`/doctors/${id}/schedules`, !!id)
  const exceptions = useLoad<Exc[]>(`/doctors/${id}/exceptions?from_date=${today()}`, !!id)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [conflict, setConflict] = useState<{ id: string; start_at: string }[]>([])
  const [retry, setRetry] = useState<(() => Promise<unknown>) | null>(null)
  const canManage = can('schedule:manage') || (selfMode && can('schedule:self'))

  const run = async (fn: (force: boolean) => Promise<unknown>, ok: string) => {
    setErr(''); setMsg(''); setConflict([]); setRetry(null)
    try {
      await fn(false); setMsg(ok); schedules.reload(); exceptions.reload()
    } catch (x) {
      const e = x as Error & { code?: string; details?: { reservations?: { id: string; start_at: string }[] } }
      if (e.code === 'schedule_conflict') {
        setConflict(e.details?.reservations ?? [])
        setRetry(() => async () => { await fn(true); setMsg(ok); setConflict([]); setRetry(null); schedules.reload(); exceptions.reload() })
        setErr(e.message)
      } else setErr(e.message)
    }
  }

  if (!doctor) return me.loading || other.loading ? <Loading /> : <Alert kind="error">{me.error || other.error || 'Doctor not found'}</Alert>
  const clinicName = (cid: string | null) => (cid ? clinics.data?.find((c) => c.id === cid)?.name ?? cid : 'All clinics')
  const myClinics = (clinics.data ?? []).filter((c) => doctor.clinics.some((d) => d.clinic_id === c.id && d.status === 'active'))

  return (
    <>
      <h1>Schedule: {doctor.full_name}</h1>
      <p>{!selfMode && <Link to={`/doctors/${doctor.id}`}>Back to profile</Link>}</p>
      {msg && <Alert kind="success">{msg}</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      {conflict.length > 0 && (
        <Alert kind="error">
          <p>{conflict.length} booking(s) would be left outside working time:</p>
          <ul>{conflict.map((c) => <li key={c.id}>{new Date(c.start_at).toLocaleString()}</li>)}</ul>
          {retry && <Button variant="secondary" onClick={() => retry()}>Proceed anyway and flag them</Button>}
        </Alert>
      )}

      <h2>Weekly hours</h2>
      <Table rows={schedules.data ?? []} rowKey={(s) => s.id} empty="No working hours set yet" columns={[
        { header: 'Day', cell: (s) => DAYS[s.day_of_week] },
        { header: 'Hours', cell: (s) => `${s.start} – ${s.end}` },
        { header: 'Clinic', cell: (s) => clinicName(s.clinic_id) },
        { header: 'Slot', cell: (s) => `${s.slot_duration_minutes ?? 'default'} min${s.buffer_minutes ? ` + ${s.buffer_minutes} buffer` : ''}` },
        { header: 'Breaks', cell: (s) => s.breaks.map((b) => `${b.start}–${b.end}`).join(', ') || '—' },
        { header: 'Valid', cell: (s) => `${s.effective_from}${s.effective_to ? ` to ${s.effective_to}` : ' onwards'}` },
        { header: 'Status', cell: (s) => s.status },
        ...(canManage ? [{ header: 'Actions', cell: (s: Sched) => (
          <Button variant="secondary" onClick={() => run((force) => patch(`/doctors/${id}/schedules/${s.id}`, { status: s.status === 'active' ? 'inactive' : 'active', force }), 'Schedule updated.')}>
            {s.status === 'active' ? 'Deactivate' : 'Activate'}
          </Button>) }] : []),
      ]} />
      {canManage && <AddSchedule clinics={myClinics} onAdd={(body) => run(() => post(`/doctors/${id}/schedules`, body), 'Working hours added.')} />}

      <h2>Leave, blocked time and overrides</h2>
      <Table rows={exceptions.data ?? []} rowKey={(e) => e.id} empty="Nothing upcoming" columns={[
        { header: 'Type', cell: (e) => (e.kind === 'holiday' ? 'clinic closed' : e.kind) },
        { header: 'Dates', cell: (e) => (e.start_date === e.end_date ? e.start_date : `${e.start_date} to ${e.end_date}`) + (e.start ? ` ${e.start}–${e.end}` : '') },
        { header: 'Where', cell: (e) => clinicName(e.clinic_id) },
        { header: 'Reason', cell: (e) => e.reason ?? '—' },
        ...(canManage ? [{ header: 'Actions', cell: (e: Exc) => e.kind === 'holiday' ? null : <Button variant="secondary" onClick={() => run(() => del(`/doctors/${id}/exceptions/${e.id}`), 'Removed.')}>Remove</Button> }] : []),
      ]} />
      {canManage && <AddLeave onAdd={(body) => run((force) => post(`/doctors/${id}/exceptions`, { ...body, force }), 'Saved.')} />}

      <Preview doctorId={doctor.id} clinics={myClinics} />
      {!selfMode && can('schedule:manage') && <Closures clinics={clinics.data ?? []} run={run} />}
    </>
  )
}

function AddSchedule({ clinics, onAdd }: { clinics: Clinic[]; onAdd: (b: object) => void }) {
  const [clinic, setClinic] = useState('')
  const [day, setDay] = useState('0')
  const [start, setStart] = useState('09:00')
  const [end, setEnd] = useState('13:00')
  const [slot, setSlot] = useState('15')
  const [from, setFrom] = useState(today())
  const [tele, setTele] = useState(false)
  return (
    <fieldset style={{ margin: '1rem 0' }}>
      <legend><strong>Add working hours</strong></legend>
      <div style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', alignItems: 'end' }}>
        <div><label htmlFor="s-clinic">Clinic</label><br /><select id="s-clinic" value={clinic} onChange={(e) => setClinic(e.target.value)}><option value="">Select</option>{clinics.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
        <div><label htmlFor="s-day">Day</label><br /><select id="s-day" value={day} onChange={(e) => setDay(e.target.value)}>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></div>
        <FormField id="s-start" label="From" type="time" value={start} onChange={(e) => setStart(e.target.value)} />
        <FormField id="s-end" label="To" type="time" value={end} onChange={(e) => setEnd(e.target.value)} />
        <FormField id="s-slot" label="Slot (min)" type="number" min="5" value={slot} onChange={(e) => setSlot(e.target.value)} />
        <FormField id="s-from" label="Valid from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        <label><input type="checkbox" checked={tele} onChange={(e) => setTele(e.target.checked)} /> Teleconsultation</label>
        <div style={{ marginBottom: '1rem' }}>
          <Button disabled={!clinic} onClick={() => onAdd({ clinic_id: clinic, day_of_week: Number(day), start, end, slot_duration_minutes: Number(slot), effective_from: from, consultation_types: tele ? ['in_person', 'teleconsultation'] : ['in_person'] })}>Add</Button>
        </div>
      </div>
    </fieldset>
  )
}

function AddLeave({ onAdd }: { onAdd: (b: object) => void }) {
  const [kind, setKind] = useState('leave')
  const [from, setFrom] = useState(today())
  const [to, setTo] = useState('')
  const [reason, setReason] = useState('')
  return (
    <fieldset style={{ margin: '1rem 0' }}>
      <legend><strong>Add leave</strong></legend>
      <div style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', alignItems: 'end' }}>
        <div><label htmlFor="l-kind">Type</label><br /><select id="l-kind" value={kind} onChange={(e) => setKind(e.target.value)}><option value="leave">Leave</option><option value="emergency">Emergency leave</option></select></div>
        <FormField id="l-from" label="From" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        <FormField id="l-to" label="To (optional)" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        <FormField id="l-reason" label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        <div style={{ marginBottom: '1rem' }}><Button onClick={() => onAdd({ kind, start_date: from, end_date: to || from, reason: reason || null })}>Add</Button></div>
      </div>
    </fieldset>
  )
}

function Preview({ doctorId, clinics }: { doctorId: string; clinics: Clinic[] }) {
  const [clinic, setClinic] = useState('')
  const [from, setFrom] = useState(today())
  const q = clinic ? `/doctors/${doctorId}/availability?clinic_id=${clinic}&from_date=${from}&to_date=${new Date(new Date(from).getTime() + 6 * 864e5).toISOString().slice(0, 10)}` : ''
  const { data, loading } = useLoad<Slots>(q, !!clinic)
  const byDay = new Map<string, string[]>()
  data?.slots.forEach((s) => byDay.set(s.local_date, [...(byDay.get(s.local_date) ?? []), s.local_start]))
  return (
    <section aria-label="Availability preview">
      <h2>Availability preview (7 days)</h2>
      <div style={{ display: 'flex', gap: '.75rem', alignItems: 'end' }}>
        <div><label htmlFor="p-clinic">Clinic</label><br /><select id="p-clinic" value={clinic} onChange={(e) => setClinic(e.target.value)}><option value="">Select</option>{clinics.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
        <FormField id="p-from" label="Starting" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
      </div>
      {loading && <Loading />}
      {clinic && !loading && byDay.size === 0 && <p>No open slots in this period.</p>}
      {[...byDay].map(([d, times]) => (
        <p key={d}><strong>{d}</strong>{data ? ` (${data.timezone})` : ''}: {times.join(', ')}</p>
      ))}
    </section>
  )
}

function Closures({ clinics, run }: { clinics: Clinic[]; run: (fn: (force: boolean) => Promise<unknown>, ok: string) => void }) {
  const [clinic, setClinic] = useState('')
  const [from, setFrom] = useState(today())
  const [to, setTo] = useState('')
  const [reason, setReason] = useState('')
  const list = useLoad<Exc[]>(`/clinics/${clinic}/closures?from_date=${today()}`, !!clinic)
  return (
    <section aria-label="Clinic closures">
      <h2>Clinic closures and holidays</h2>
      <div style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', alignItems: 'end' }}>
        <div><label htmlFor="c-clinic">Clinic</label><br /><select id="c-clinic" value={clinic} onChange={(e) => setClinic(e.target.value)}><option value="">Select</option>{clinics.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
        <FormField id="c-from" label="From" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        <FormField id="c-to" label="To (optional)" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        <FormField id="c-reason" label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        <div style={{ marginBottom: '1rem' }}>
          <Button disabled={!clinic} onClick={() => run(async (force) => { await post(`/clinics/${clinic}/closures`, { start_date: from, end_date: to || from, reason: reason || null, force }); list.reload() }, 'Closure added.')}>Close clinic</Button>
        </div>
      </div>
      {clinic && (
        <Table rows={list.data ?? []} rowKey={(e) => e.id} empty="No upcoming closures" columns={[
          { header: 'Dates', cell: (e) => (e.start_date === e.end_date ? e.start_date : `${e.start_date} to ${e.end_date}`) },
          { header: 'Reason', cell: (e) => e.reason ?? '—' },
          { header: 'Actions', cell: (e) => <Button variant="secondary" onClick={() => run(async () => { await del(`/clinics/${clinic}/closures/${e.id}`); list.reload() }, 'Closure removed.')}>Remove</Button> },
        ]} />
      )}
    </section>
  )
}
