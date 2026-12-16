import { useState } from 'react'
import { ClosedNote } from '../components/ClosedNote'
import { DateTile, PageHead } from '../components/portal'
import { ProfileSelect, type Profile } from '../components/ProfileSelect'
import { Alert, Button, EmptyState, Loading, Table } from '../components/ui'
import { download } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Summary { id: string; display_reference: string; reference: string; revision: number; status: string; issued_at: string | null; clinic_name: string; doctor_name: string; medicines: string[]; is_new: boolean; superseded_by: string | null }
interface Item { name: string; dose: string; frequency: string; duration_days: number | null; food: string | null; instructions: string | null }
interface Detail { id: string; display_reference: string; status: string; clinic_name: string; doctor_name: string; issued_at: string | null; items: Item[]; advice: string | null; follow_up_note: string | null; follow_up_date: string | null; superseded_by: string | null }

const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString([], { dateStyle: 'medium' }) : '—')

/** The patient's own prescription history, per profile, with a downloadable PDF. */
export function MyPrescriptions() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [pick, setPick] = useState('')
  const pid = pick || profiles.data?.[0]?.id || ''
  return (
    <>
      <PageHead icon="pill" title="My prescriptions" lead="What your doctors have prescribed, newest first." />
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <ProfileSelect legend="Profile" profiles={profiles.data ?? []} value={pid} onChange={setPick} />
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
      {!list.data ? <Loading /> : list.data.length === 0 ? <EmptyState title="No prescriptions yet" /> : (
        <div className="cards">
          {list.data.map((s) => (
            <article key={s.id} className="card" aria-label={`Prescription ${s.display_reference}`}>
              <ul className="rows">
                <li>
                  {s.issued_at && <DateTile iso={s.issued_at} />}
                  <span className="row-main"><strong>{s.doctor_name}</strong><small>{s.clinic_name} · {day(s.issued_at)}</small><small>{s.display_reference}</small></span>
                  {s.is_new && <span className="pill info">New</span>}
                  <span className={`pill ${s.status === 'superseded' ? 'warn' : 'good'}`}>{s.status === 'superseded' ? 'Replaced by a newer revision' : 'Current'}</span>
                </li>
              </ul>
              <p className="chips">{s.medicines.length ? s.medicines.map((m) => <span key={m}>{m}</span>) : <span>Advice only</span>}</p>
              <p className="actions" style={{ marginTop: '.9rem' }}><Button variant="secondary" onClick={() => { setOpenId(s.id); list.reload() }}>View</Button><Button variant="secondary" onClick={() => get(s)}>Download PDF</Button></p>
            </article>
          ))}
        </div>
      )}
      {openId && detail.data && (
        <section className="card" aria-label="Prescription detail">
          <h2>{detail.data.display_reference}</h2>
          {detail.data.status === 'superseded' && <Alert kind="info">This revision has been replaced by a newer one. Use the latest revision.</Alert>}
          <p>{detail.data.doctor_name} · {detail.data.clinic_name} · {day(detail.data.issued_at)}</p>
          {detail.data.items.length > 0 && (
            <Table rows={detail.data.items.map((i, k) => ({ ...i, k: String(k) }))} rowKey={(i) => i.k} columns={[
              { header: 'Medicine', cell: (i) => <strong>{i.name}</strong> },
              { header: 'Dose', cell: (i) => i.dose },
              { header: 'How often', cell: (i) => i.frequency },
              { header: 'For', cell: (i) => (i.duration_days ? `${i.duration_days} days` : '—') },
              { header: 'Instructions', cell: (i) => [i.food?.replaceAll('_', ' '), i.instructions].filter(Boolean).join(' · ') || '—' },
            ]} />
          )}
          {detail.data.advice && <p><strong>Advice:</strong> {detail.data.advice}</p>}
          {(detail.data.follow_up_note || detail.data.follow_up_date) && <p><strong>Follow-up:</strong> {[detail.data.follow_up_note, detail.data.follow_up_date && `on or after ${detail.data.follow_up_date}`].filter(Boolean).join(' · ')}</p>}
        </section>
      )}
    </section>
  )
}
