import { useState } from 'react'
import { Alert, Button, EmptyState, Loading, Table } from '../components/ui'
import { ReasonDialog } from '../components/ReasonDialog'
import { post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useLoad } from '../lib/useLoad'
import { useRefresh } from '../lib/useRefresh'

interface Item {
  appointment_id: string; reference: string; queue_number: number; position: number | null; patient_name: string
  status: string; state: string; priority: boolean; priority_reason: string | null; arrived_at: string | null
  scheduled_start: string; arrival: string | null; waited_minutes: number | null; walk_in: boolean
}
interface DoctorQueue { doctor_id: string; doctor_name: string; clinic_id: string; clinic_name: string; in_consultation: Item[]; waiting: Item[]; completed_today: number; still_expected: number }
interface Queue { day: string; doctors: DoctorQueue[] }

const time = (iso: string | null) => (iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '—')

/** Doctor-wise waiting queue for today. Doctors see their own; the front desk sees the clinic's. */
export function QueuePage() {
  const { can } = useAuth()
  const q = useLoad<Queue>('/queue')
  useRefresh(q.reload)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const [ask, setAsk] = useState<{ item: Item; action: 'prioritize' | 'deprioritize' } | null>(null)
  const canPriority = can('queue:priority')
  const isDoctor = can('appointment:consult')

  const run = async (fn: () => Promise<unknown>, ok = '') => {
    setErr(''); setMsg('')
    try { await fn(); setMsg(ok); setAsk(null); q.reload() } catch (x) { setErr((x as Error).message) }
  }
  const act = (i: Item, action: string, reason?: string) => run(() => post(`/appointments/${i.appointment_id}/queue`, { action, reason }))
  const callNext = (d: DoctorQueue) => run(async () => { const a = await post<{ patient_name: string }>('/queue/call-next', { clinic_id: d.clinic_id, doctor_id: isDoctor ? undefined : d.doctor_id }); setMsg(`Called ${a.patient_name}`) })
  const setStatus = (i: Item, status: string) => run(() => post(`/appointments/${i.appointment_id}/status`, { status }))

  if (q.loading && !q.data) return <Loading />
  return (
    <>
      <h1>Queue {q.data ? `— ${q.data.day}` : ''}</h1>
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || q.error) && <Alert kind="error">{err || q.error}</Alert>}
      {q.data?.doctors.length === 0 && <EmptyState title="No appointments today." />}
      {q.data?.doctors.map((d) => (
        <section key={`${d.clinic_id}-${d.doctor_id}`} aria-label={`Queue for ${d.doctor_name}`} className="panel">
          <h2>{d.doctor_name} <small className="muted" style={{ fontWeight: 'normal' }}>({d.clinic_name})</small></h2>
          <p>
            {d.waiting.length} waiting · {d.in_consultation.length} in consultation · {d.completed_today} done · {d.still_expected} still expected{' '}
            <Button onClick={() => callNext(d)} disabled={d.waiting.length === 0}>Call next</Button>
          </p>
          {d.in_consultation.length > 0 && (
            <Table rows={d.in_consultation} rowKey={(i) => i.appointment_id} columns={[
              { header: 'No.', cell: (i) => `#${i.queue_number}` },
              { header: 'In consultation', cell: (i) => i.patient_name },
              { header: 'Actions', cell: (i) => isDoctor ? <Button onClick={() => setStatus(i, 'completed')}>Complete</Button> : null },
            ]} />
          )}
          <Table rows={d.waiting} rowKey={(i) => i.appointment_id} empty="Nobody waiting" columns={[
            { header: 'Next', cell: (i) => i.position },
            { header: 'No.', cell: (i) => `#${i.queue_number}` },
            { header: 'Patient', cell: (i) => <>{i.patient_name}{i.walk_in && ' (walk-in)'}{i.priority && <strong title={i.priority_reason ?? ''}> ★ priority</strong>}</> },
            { header: 'Slot / arrived', cell: (i) => `${time(i.scheduled_start)} / ${time(i.arrived_at)}${i.arrival && i.arrival !== 'on_time' ? ` (${i.arrival})` : ''}` },
            { header: 'Waiting', cell: (i) => (i.waited_minutes != null ? `${i.waited_minutes} min` : '—') },
            { header: 'State', cell: (i) => i.state },
            { header: 'Actions', cell: (i) => (
              <>
                {i.state === 'waiting' ? <Button variant="secondary" onClick={() => act(i, 'call')}>Call</Button> : <Button variant="secondary" onClick={() => act(i, 'uncall')}>Withdraw call</Button>}{' '}
                {isDoctor && <Button onClick={() => setStatus(i, 'in_consultation')}>Start</Button>}{' '}
                {canPriority && <Button variant="secondary" onClick={() => (i.priority ? setAsk({ item: i, action: 'deprioritize' }) : setAsk({ item: i, action: 'prioritize' }))}>{i.priority ? 'Remove priority' : 'Priority'}</Button>}
              </>) },
          ]} />
        </section>
      ))}
      {ask && <ReasonDialog title={ask.action === 'prioritize' ? 'Mark as priority' : 'Remove priority'} onClose={() => setAsk(null)} onSubmit={(r) => act(ask.item, ask.action, r)} />}
    </>
  )
}
