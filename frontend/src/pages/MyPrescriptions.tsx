import { useState } from 'react'
import { ClosedNote } from '../components/ClosedNote'
import { Alert, Button, Loading, Table } from '../components/ui'
import { download } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Profile { id: string; first_name: string; last_name: string | null; relationship: string; records_open?: boolean }
interface Summary { id: string; display_reference: string; reference: string; revision: number; status: string; issued_at: string | null; clinic_name: string; doctor_name: string; medicines: string[]; is_new: boolean; superseded_by: string | null }
interface Item { name: string; dose: string; frequency: string; duration_days: number | null; food: string | null; instructions: string | null }
interface Detail { id: string; display_reference: string; status: string; clinic_name: string; doctor_name: string; issued_at: string | null; items: Item[]; advice: string | null; follow_up_note: string | null; follow_up_date: string | null; superseded_by: string | null }

const name = (p: Profile) => `${p.first_name} ${p.last_name ?? ''}`.trim() + (p.relationship === 'self' ? ' (me)' : ` (${p.relationship})`)
const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString([], { dateStyle: 'medium' }) : '—')

/** The patient's own prescription history, per profile, with a downloadable PDF. */
export function MyPrescriptions() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [pick, setPick] = useState('')
  const pid = pick || profiles.data?.[0]?.id || ''
  return (
    <>
      <h1>My prescriptions</h1>
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <label htmlFor="rx-profile"><strong>Profile</strong></label><br />
          <select id="rx-profile" value={pid} onChange={(e) => setPick(e.target.value)}>{profiles.data?.map((p) => <option key={p.id} value={p.id}>{name(p)}</option>)}</select>
          {pid && (profiles.data?.find((p) => p.id === pid)?.records_open === false ? <ClosedNote /> : <List key={pid} pid={pid} />)}
        </>
      )}
    </>
  )
}

function List({ pid }: { pid: string }) {
  const list = useLoad<Summary[]>(`/me/patients/${pid}/prescriptions`)
  const [openId, setOpenId] = useState('')
  const [err, setErr] = useState('')
  const detail = useLoad<Detail>(`/me/prescriptions/${openId}`, !!openId)
  const get = (s: { id: string; reference: string }) => download(`/me/prescriptions/${s.id}/pdf`, `${s.reference}.pdf`).catch((e: Error) => setErr(e.message))
  return (
    <section aria-label="Prescriptions">
      {(err || list.error) && <Alert kind="error">{err || list.error}</Alert>}
      <Table rows={list.data ?? []} rowKey={(s) => s.id} empty="No prescriptions yet" columns={[
        { header: 'Issued', cell: (s) => day(s.issued_at) },
        { header: 'Reference', cell: (s) => <>{s.display_reference}{s.is_new && <strong> · New</strong>}</> },
        { header: 'Medicines', cell: (s) => s.medicines.join(', ') || 'Advice only' },
        { header: 'Doctor / clinic', cell: (s) => `${s.doctor_name}, ${s.clinic_name}` },
        { header: 'Status', cell: (s) => (s.status === 'superseded' ? 'Replaced by a newer revision' : 'Current') },
        { header: 'Actions', cell: (s) => <><Button variant="secondary" onClick={() => { setOpenId(s.id); list.reload() }}>View</Button>{' '}<Button variant="secondary" onClick={() => get(s)}>Download PDF</Button></> },
      ]} />
      {openId && detail.data && (
        <section aria-label="Prescription detail">
          <h2>{detail.data.display_reference}</h2>
          {detail.data.status === 'superseded' && <Alert kind="info">This revision has been replaced by a newer one. Use the latest revision.</Alert>}
          <p>{detail.data.doctor_name} · {detail.data.clinic_name} · {day(detail.data.issued_at)}</p>
          <ol>{detail.data.items.map((i, k) => <li key={k}><strong>{i.name}</strong>: {i.dose}, {i.frequency}{i.duration_days ? `, ${i.duration_days} days` : ''}{i.food ? `, ${i.food.replaceAll('_', ' ')}` : ''}{i.instructions ? ` — ${i.instructions}` : ''}</li>)}</ol>
          {detail.data.advice && <p><strong>Advice:</strong> {detail.data.advice}</p>}
          {(detail.data.follow_up_note || detail.data.follow_up_date) && <p><strong>Follow-up:</strong> {[detail.data.follow_up_note, detail.data.follow_up_date && `on or after ${detail.data.follow_up_date}`].filter(Boolean).join(' · ')}</p>}
        </section>
      )}
    </section>
  )
}
