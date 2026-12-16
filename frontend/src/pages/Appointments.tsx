import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Icon } from '../components/icons'
import { Choice, DateTile, PageHead } from '../components/portal'
import { Alert, Button, buttonClass, EmptyState, FormField, Loading, Modal, Status, Table } from '../components/ui'
import { SlotPicker, type Slot } from '../components/SlotPicker'
import { post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ProfileSelect, type Profile } from '../components/ProfileSelect'
import { useLoad } from '../lib/useLoad'

export interface Appt {
  id: string; reference: string; status: string; source: string; clinic_id: string; clinic_name: string; timezone: string
  doctor_id: string; doctor_name: string; patient_name: string; start_at: string; end_at: string
  consultation_type: string; reason: string | null; symptoms: string | null; needs_attention: boolean
  reschedule_count: number; cancelled_reason: string | null; actions: string[]
  queue_number: number | null; queue_state: string | null; arrival: string | null; priority: boolean; checked_in_at: string | null
}
interface Detail extends Appt { history: { to_status: string; from_status: string | null; event: string; reason: string | null; detail: string | null; created_at: string }[] }
interface Clinic { id: string; name: string }

const STATUSES = ['requested', 'confirmed', 'checked_in', 'waiting', 'in_consultation', 'completed', 'cancelled', 'no_show']
const QUEUE_ACTIONS = ['call', 'uncall', 'prioritize', 'deprioritize'] // handled on the Queue page
const LABEL: Record<string, string> = { confirmed: 'Confirm', cancelled: 'Cancel', checked_in: 'Check in', waiting: 'Waiting', in_consultation: 'Start', completed: 'Complete', no_show: 'No show', reschedule: 'Reschedule' }
const human = (s: string) => s.replaceAll('_', ' ')
const when = (a: Appt) => new Date(a.start_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short', timeZone: a.timezone })

/** The appointment list for everyone: patients see their own, doctors theirs, staff the clinic's. */
export function Appointments() {
  const { can } = useAuth()
  const isPatient = can('appointment:self')
  const clinics = useLoad<Clinic[]>('/clinics', !isPatient)
  const [f, setF] = useState({ clinic_id: '', status: '', date: '', when: isPatient ? 'upcoming' : '' })
  const profiles = useLoad<Profile[]>('/me/patients', isPatient)
  const [who, setWho] = useState('')
  const qs = new URLSearchParams()
  if (f.clinic_id) qs.set('clinic_id', f.clinic_id)
  if (f.status) qs.set('status', f.status)
  if (f.date) { qs.set('from_date', f.date); qs.set('to_date', f.date) }
  if (f.when) qs.set('when', f.when)
  if (who) qs.set('patient_id', who)
  const list = useLoad<Appt[]>(`/appointments?${qs}`)
  const [open, setOpen] = useState<Detail | null>(null)
  const [ask, setAsk] = useState<{ appt: Appt; kind: 'cancelled' | 'reschedule'; reverse?: boolean } | null>(null)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setErr(''); setMsg('')
    try { await fn(); setMsg(ok); setAsk(null); setOpen(null); list.reload() } catch (x) { setErr((x as Error).message) }
  }
  const run = (a: Appt, action: string) => {
    if (action === 'cancelled' || action === 'reschedule') setAsk({ appt: a, kind: action })
    else if (action === 'confirmed' && ['checked_in', 'waiting'].includes(a.status)) setAsk({ appt: a, kind: 'cancelled', reverse: true })
    else act(() => post(`/appointments/${a.id}/status`, { status: action }), `Marked ${human(action)}.`)
  }
  const show = async (a: Appt) => {
    const { api } = await import('../lib/api')
    setOpen(await api<Detail>(`/appointments/${a.id}`))
  }

  const actionButtons = (a: Appt) => a.actions.filter((x) => !QUEUE_ACTIONS.includes(x)).map((x) => (
    <Button key={x} variant="secondary" onClick={() => run(a, x)}>{x === 'confirmed' && ['checked_in', 'waiting'].includes(a.status) ? 'Undo check-in' : LABEL[x] ?? x}</Button>
  ))

  return (
    <>
      <PageHead icon="calendar" title={isPatient ? 'My appointments' : 'Appointments'}>
        {isPatient ? <Link className={buttonClass()} to="/book"><Icon name="add" />Book an appointment</Link> : can('appointment:manage') && <Link className={buttonClass()} to="/appointments/new"><Icon name="add" />Book for a patient</Link>}
      </PageHead>
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || list.error) && <Alert kind="error">{err || list.error}</Alert>}
      <div className="toolbar">
        {isPatient && <ProfileSelect profiles={profiles.data ?? []} value={who} onChange={setWho} all="Everyone" />}
        {isPatient && <Choice legend="Show" value={f.when} onChange={(when) => setF({ ...f, when })} options={[['upcoming', 'Upcoming'], ['past', 'Past'], ['', 'All']]} />}
        {!isPatient && (
          <div><label htmlFor="f-clinic">Clinic</label><br />
            <select id="f-clinic" value={f.clinic_id} onChange={(e) => setF({ ...f, clinic_id: e.target.value })}>
              <option value="">All</option>{clinics.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select></div>
        )}
        <div><label htmlFor="f-status">Status</label><br />
          <select id="f-status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="">Any</option>{STATUSES.map((s) => <option key={s} value={s}>{human(s)}</option>)}
          </select></div>
        <FormField id="f-date" label="Date" type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} />
        {!isPatient && (
          <div><label htmlFor="f-when">Show</label><br />
            <select id="f-when" value={f.when} onChange={(e) => setF({ ...f, when: e.target.value })}>
              <option value="">All by date</option><option value="upcoming">Upcoming</option><option value="past">Past</option>
            </select></div>
        )}
      </div>
      {list.loading ? <Loading /> : isPatient ? (
        !list.data?.length ? <EmptyState title="No appointments found" /> : (
          <ul className="stack" style={{ listStyle: 'none', padding: 0 }}>
            {list.data.map((a) => (
              <li key={a.id} className="card">
                <ul className="rows">
                  <li style={{ padding: 0 }}>
                    <DateTile iso={a.start_at} timeZone={a.timezone} />
                    <span className="row-main">
                      <strong>{a.doctor_name}</strong>
                      <small>{when(a)} · {a.clinic_name}</small>
                      <small>{a.patient_name} · {human(a.consultation_type)} · {a.reference}</small>
                    </span>
                    <Status value={a.status} />
                    <span className="actions">
                      <Button variant="secondary" onClick={() => show(a)}>Details</Button>
                      {actionButtons(a)}
                    </span>
                  </li>
                </ul>
              </li>
            ))}
          </ul>
        )
      ) : (
        <Table rows={list.data ?? []} rowKey={(a) => a.id} empty="No appointments found" columns={[
          { header: 'When', cell: (a) => <button type="button" className="linklike" onClick={() => show(a)}>{when(a)}</button> },
          { header: 'Patient', cell: (a) => a.patient_name },
          { header: 'Doctor', cell: (a) => a.doctor_name },
          { header: 'Clinic', cell: (a) => a.clinic_name },
          { header: 'Status', cell: (a) => <><Status value={a.status} />{a.needs_attention && <strong title="Doctor's hours changed"> ⚠ needs attention</strong>}</> },
          { header: 'Ref', cell: (a) => a.reference },
          ...(can('billing:manage') ? [{ header: 'Bill', cell: (a: Appt) => (['cancelled', 'no_show', 'requested'].includes(a.status) ? '—' : <Link to={`/billing/new?appointment=${a.id}&clinic=${a.clinic_id}`}>Invoice</Link>) }] : []),
          { header: 'Actions', cell: actionButtons },
        ]} />
      )}
      <Modal title={open ? `Appointment ${open.reference}` : ''} open={!!open} onClose={() => setOpen(null)}>
        {open && (
          <>
            <p>{open.patient_name} with {open.doctor_name}, {when(open)} ({human(open.consultation_type)})</p>
            {open.reason && <p>Reason: {open.reason}</p>}
            {open.symptoms && <p>Symptoms: {open.symptoms}</p>}
            {open.cancelled_reason && <p>Cancelled: {open.cancelled_reason}</p>}
            {can('appointment:manage') && <Notes id={open.id} />}
            <h3>History</h3>
            <ol>{open.history.map((h, i) => <li key={i}>{new Date(h.created_at).toLocaleString()}: {h.event === 'rescheduled' ? 'rescheduled' : human(h.to_status)}{h.reason ? ` (${h.reason})` : ''}</li>)}</ol>
          </>
        )}
      </Modal>
      {ask?.kind === 'cancelled' && <CancelDialog appt={ask.appt} onClose={() => setAsk(null)} onSubmit={(reason) => ask.reverse ? act(() => post(`/appointments/${ask.appt.id}/status`, { status: 'confirmed', reason }), 'Check-in reversed.') : act(() => post(`/appointments/${ask.appt.id}/cancel`, { reason }), 'Appointment cancelled.')} />}
      {ask?.kind === 'reschedule' && <RescheduleDialog appt={ask.appt} discover={isPatient} onClose={() => setAsk(null)} onSubmit={(start_at) => act(() => post(`/appointments/${ask.appt.id}/reschedule`, { start_at }), 'Appointment rescheduled.')} />}
    </>
  )
}

function CancelDialog({ appt, onClose, onSubmit }: { appt: Appt; onClose: () => void; onSubmit: (reason: string) => void }) {
  const [reason, setReason] = useState('')
  return (
    <Modal title={appt.status === 'requested' ? 'Reject or withdraw request' : 'Cancel appointment'} open onClose={onClose}>
      <FormField id="c-reason" label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} />
      <Button disabled={reason.trim().length < 3} onClick={() => onSubmit(reason.trim())}>Confirm</Button>
    </Modal>
  )
}

function RescheduleDialog({ appt, discover, onClose, onSubmit }: { appt: Appt; discover: boolean; onClose: () => void; onSubmit: (iso: string) => void }) {
  const [slot, setSlot] = useState<Slot | null>(null)
  return (
    <Modal title="Reschedule" open onClose={onClose}>
      <SlotPicker doctorId={appt.doctor_id} clinicId={appt.clinic_id} ctype={appt.consultation_type} discover={discover} picked={slot?.start_at} onPick={setSlot} />
      <Button disabled={!slot} onClick={() => slot && onSubmit(slot.start_at)}>Move appointment</Button>
    </Modal>
  )
}

interface Note { id: string; author_name: string | null; note: string; created_at: string }

function Notes({ id }: { id: string }) {
  const notes = useLoad<Note[]>(`/appointments/${id}/notes`)
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const add = async () => { setErr(''); try { await post(`/appointments/${id}/notes`, { note: text }); setText(''); notes.reload() } catch (x) { setErr((x as Error).message) } }
  return (
    <section aria-label="Front-desk notes">
      <h3>Front-desk notes</h3>
      {err && <Alert kind="error">{err}</Alert>}
      <ul>{notes.data?.map((n) => <li key={n.id}>{new Date(n.created_at).toLocaleString()} {n.author_name}: {n.note}</li>)}</ul>
      <FormField id="note" label="Add a note (not clinical)" value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} />
      <Button variant="secondary" disabled={!text.trim()} onClick={add}>Add note</Button>
    </section>
  )
}
