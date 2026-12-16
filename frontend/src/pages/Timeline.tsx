import { useState } from 'react'
import { ClosedNote } from '../components/ClosedNote'
import { Link, useParams } from 'react-router-dom'
import { Select } from '../components/Reports'
import { Icon, type IconName } from '../components/icons'
import { PageHead } from '../components/portal'
import { ProfileSelect } from '../components/ProfileSelect'
import { Alert, Button, EmptyState, FormField, Loading, Modal } from '../components/ui'
import { RECORD_TYPES, typeLabel } from '../lib/recordTypes'
import { useLoad } from '../lib/useLoad'

interface Entry {
  id: string; kind: string; occurred_at: string; title: string; summary: string | null; via_consent: boolean; current: boolean
  appointment_id: string | null; details: Record<string, string>
  source: { label: string; organisation: string | null }; author: { name: string | null }
}
interface Facet { id: string; name: string }
interface Data { entries: Entry[]; total: number; clinics: Facet[]; doctors: Facet[]; not_shared: string[] }
interface Profile { id: string; first_name: string; last_name: string | null; relationship: string; records_open?: boolean }

const KINDS: Record<string, string> = {
  visit: 'Visit', consultation: 'Consultation', prescription: 'Prescription', report: 'Report', document: 'Patient upload', allergy: 'Allergy',
  condition: 'Condition', medication: 'Medication', procedure: 'Surgery or procedure', vaccination: 'Vaccination', vitals: 'Vitals',
}
const PICTURE: Record<string, IconName> = { visit: 'clinic', consultation: 'doctor', prescription: 'pill', report: 'file', document: 'upload', allergy: 'bell', condition: 'heart', medication: 'pill', procedure: 'plus', vaccination: 'tick', vitals: 'chart' }
const day = (iso: string) => new Date(iso).toLocaleDateString([], { dateStyle: 'medium' })
const NONE = { type: '', clinic_id: '', doctor_id: '', date_from: '', date_to: '' }

/** The doctor's view of a patient, from an appointment. */
export function PatientTimeline() {
  const { id } = useParams()
  return (
    <>
      <p><Link to="/workspace">← My day</Link> · <Link to={`/workspace/${id}`}>Patient chart</Link></p>
      <h1>Timeline</h1>
      <Events path={`/appointments/${id}/timeline`} />
    </>
  )
}

export function MyTimeline() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [pick, setPick] = useState('')
  const pid = pick || profiles.data?.[0]?.id || ''
  return (
    <>
      <PageHead icon="heart" title="My timeline" lead="Visits, prescriptions, reports and more, in date order." />
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <ProfileSelect legend="Profile" profiles={profiles.data ?? []} value={pid} onChange={setPick} />
          {pid && (profiles.data?.find((p) => p.id === pid)?.records_open === false ? <ClosedNote /> : <Events key={pid} path={`/me/patients/${pid}/timeline`} />)}
        </>
      )}
    </>
  )
}

function Events({ path }: { path: string }) {
  const [f, setF] = useState(NONE)
  const [offset, setOffset] = useState(0)
  const [open, setOpen] = useState<Entry | null>(null)
  const query = new URLSearchParams(Object.entries({ ...f, offset: String(offset) }).filter(([, v]) => v)).toString()
  const list = useLoad<Data>(`${path}?${query}`)
  const set = (k: keyof typeof NONE, v: string) => { setF({ ...f, [k]: v }); setOffset(0) }
  const d = list.data
  const related = open?.appointment_id ? d?.entries.filter((e) => e.appointment_id === open.appointment_id && !(e.id === open.id && e.kind === open.kind)) ?? [] : []
  return (
    <>
      <form aria-label="Filters" onSubmit={(e) => e.preventDefault()} className="toolbar">
        <Select id="f-type" label="Record type" value={f.type} onChange={(v) => set('type', v)}><option value="">All</option>{RECORD_TYPES.map(([k, l]) => <option key={k} value={k}>{k === 'documents' ? 'Patient uploads' : l}</option>)}</Select>
        <Select id="f-clinic" label="Clinic" value={f.clinic_id} onChange={(v) => set('clinic_id', v)}><option value="">All</option>{d?.clinics.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select>
        <Select id="f-doctor" label="Doctor" value={f.doctor_id} onChange={(v) => set('doctor_id', v)}><option value="">All</option>{d?.doctors.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select>
        <FormField id="f-from" label="From" type="date" value={f.date_from} onChange={(e) => set('date_from', e.target.value)} />
        <FormField id="f-to" label="To" type="date" value={f.date_to} onChange={(e) => set('date_to', e.target.value)} />
      </form>
      {list.error && <Alert kind="error">{list.error}</Alert>}
      {d && d.not_shared.length > 0 && <Alert kind="info">The patient has not shared these from other clinics: {d.not_shared.map(typeLabel).join(', ').replace('Documents you uploaded', 'Patient uploads')}.</Alert>}
      {list.loading && !d && <Loading />}
      {d?.entries.length === 0 && <EmptyState title="Nothing matches" />}
      <ol className="timeline">
        {d?.entries.map((e) => (
          <li key={`${e.kind}-${e.id}`}>
            <span className="tile small" aria-hidden="true"><Icon name={PICTURE[e.kind] ?? 'file'} /></span>
            <div className="card">
              <small className="muted">{day(e.occurred_at)} · <strong>{KINDS[e.kind] ?? e.kind}</strong>{!e.current && ' · closed'}{e.via_consent && ' · shared with consent'}</small><br />
              <strong>{e.title}</strong>{e.summary ? ` — ${e.summary}` : ''}<br />
              <small className="muted">{e.source.label}{e.source.organisation ? ` (${e.source.organisation})` : ''} · {e.kind === 'document' ? 'uploaded' : 'recorded'} by {e.author.name ?? 'unknown'}</small>{' '}
              <Button variant="secondary" onClick={() => setOpen(e)}>Details</Button>
            </div>
          </li>
        ))}
      </ol>
      {d && d.total > d.entries.length && (
        <p>
          Showing {offset + 1}–{offset + d.entries.length} of {d.total}{' '}
          <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 100))}>Newer</Button>{' '}
          <Button variant="secondary" disabled={offset + d.entries.length >= d.total} onClick={() => setOffset(offset + 100)}>Older</Button>
        </p>
      )}
      <Modal title={open?.title ?? ''} open={!!open} onClose={() => setOpen(null)}>
        {open && (
          <>
            <p>{KINDS[open.kind]} · {day(open.occurred_at)}<br />{open.source.label} · {open.author.name ?? 'unknown'}</p>
            <dl>{Object.entries(open.details).map(([k, v]) => <div key={k}><dt><strong>{k}</strong></dt><dd>{v}</dd></div>)}</dl>
            {Object.keys(open.details).length === 0 && <p>{open.summary ?? 'No further detail.'}</p>}
            {related.length > 0 && <><h3>From the same visit</h3><ul>{related.map((e) => <li key={`${e.kind}-${e.id}`}><Button variant="secondary" onClick={() => setOpen(e)}>{KINDS[e.kind]}: {e.title}</Button></li>)}</ul></>}
          </>
        )}
      </Modal>
    </>
  )
}
