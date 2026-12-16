import { useEffect, useState, type FormEvent } from 'react'
import { ContactEdit } from '../components/ContactEdit'
import { LoginInvite } from '../components/LoginInvite'
import { ReportUpload } from '../components/Reports'
import { Alert, Button, FormField, Modal, Table } from '../components/ui'
import { api, ApiError, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ADDRESS } from '../lib/clinicForm'
import { EMERGENCY } from '../lib/contactForm'
import { useLoad } from '../lib/useLoad'

interface Clinic { id: string; name: string }
interface Hit { id: string; patient_number: string; clinic_patient_number: string; name: string; gender: string; age: number; mobile_masked: string | null }
interface Detail {
  id: string; patient_number: string; clinic_patient_number: string; first_name: string; last_name: string | null
  date_of_birth: string; gender: string; mobile: string | null; email: string | null
  address: Record<string, string | null>; emergency_contact: Record<string, string | null>; mobile_verified: boolean; is_minor?: boolean; login?: 'none' | 'invited' | 'active'; blood_group: string | null
  health_profile: Record<string, unknown> | null; missing_fields?: string[]; email_verified?: boolean
}
interface Match { patient_id: string; patient_number: string; name_masked: string; birth_year: number; mobile_masked: string | null }

const EMPTY = { first_name: '', last_name: '', date_of_birth: '', gender: 'female', mobile: '' }

export function Patients() {
  const { can } = useAuth()
  const clinics = useLoad<Clinic[]>('/clinics')
  const [clinicId, setClinicId] = useState('')
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<Hit[] | null>(null)
  const [error, setError] = useState('')
  const [detail, setDetail] = useState<Detail | null>(null)
  const [mode, setMode] = useState<'new' | 'find' | null>(null)
  const [msg, setMsg] = useState('')

  useEffect(() => { if (!clinicId && clinics.data?.length) setClinicId(clinics.data[0].id) }, [clinics.data, clinicId])
  const base = `/clinics/${clinicId}/patients`

  const search = async (e: FormEvent) => {
    e.preventDefault(); setError(''); setMsg('')
    try { setHits(await api<Hit[]>(`${base}?q=${encodeURIComponent(q)}`)) }
    catch (x) { setError((x as Error).message); setHits(null) }
  }
  const open = async (h: { id: string }) => setDetail(await api<Detail>(`${base}/${h.id}`))
  const registered = (d: Detail) => { setMode(null); setMsg(`Registered ${d.first_name} ${d.last_name ?? ''} as ${d.clinic_patient_number}.`); setDetail(d) }

  return (
    <>
      <h1>Patients</h1>
      {msg && <Alert kind="success">{msg}</Alert>}
      <div className="toolbar">
      <div>
        <label htmlFor="clinic-select"><strong>Clinic</strong></label>{' '}
        <select id="clinic-select" value={clinicId} onChange={(e) => { setClinicId(e.target.value); setHits(null) }}>
          {clinics.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      </div>
      </div>
      <form onSubmit={search} className="toolbar">
        <div style={{ flex: '1 1 16rem' }}>
        <FormField id="q" label="Search by name, patient ID, clinic number or mobile (6+ digits)" value={q} onChange={(e) => setQ(e.target.value)} minLength={3} required />
        </div>
        <div><Button type="submit" disabled={!clinicId}>Search</Button></div>
      </form>
      {can('patient:register') && (
        <p>
          <Button onClick={() => setMode('new')} disabled={!clinicId}>Register new patient</Button>{' '}
          <Button variant="secondary" onClick={() => setMode('find')} disabled={!clinicId}>Find existing MediFlow patient</Button>
        </p>
      )}
      {error && <Alert kind="error">{error}</Alert>}
      {hits && (
        <Table rows={hits} rowKey={(h) => h.id} empty="No matching patients at this clinic" columns={[
          { header: 'Clinic no.', cell: (h) => h.clinic_patient_number },
          { header: 'Name', cell: (h) => <button type="button" className="linklike" onClick={() => open(h)}>{h.name}</button> },
          { header: 'Age', cell: (h) => h.age },
          { header: 'Gender', cell: (h) => h.gender },
          { header: 'Mobile', cell: (h) => h.mobile_masked ?? '—' },
        ]} />
      )}
      <DetailModal base={base} detail={detail} canEdit={can('patient:register')} canUpload={can('report:upload')} onClose={() => setDetail(null)} onChange={setDetail} />
      <NewPatient base={base} open={mode === 'new'} onClose={() => setMode(null)} onDone={registered} />
      <FindExisting base={base} open={mode === 'find'} onClose={() => setMode(null)} onDone={registered} />
    </>
  )
}

function DetailModal({ base, detail, canEdit, canUpload, onClose, onChange }: { base: string; detail: Detail | null; canEdit: boolean; canUpload: boolean; onClose: () => void; onChange: (d: Detail) => void }) {
  const [uploaded, setUploaded] = useState('')
  useEffect(() => setUploaded(''), [detail?.id])
  if (!detail) return null
  return (
    <Modal title={`${detail.first_name} ${detail.last_name ?? ''}`} open onClose={onClose}>
      <dl>
        <dt>Clinic number</dt><dd>{detail.clinic_patient_number}</dd>
        <dt>Patient ID</dt><dd>{detail.patient_number}</dd>
        <dt>Date of birth / gender</dt><dd>{detail.date_of_birth} / {detail.gender}</dd>
        <dt>Mobile</dt><dd>{detail.mobile ?? '—'} {detail.mobile ? (detail.mobile_verified ? '(verified)' : '(not verified)') : ''}</dd>
        <dt>Email</dt><dd>{detail.email ?? '—'} {detail.email ? (detail.email_verified ? '(verified)' : '(not verified)') : ''}</dd>
        <dt>Address</dt><dd>{ADDRESS.map(([k]) => detail.address[k]).filter(Boolean).join(', ') || '—'}</dd>
        <dt>Emergency contact</dt><dd>{EMERGENCY.map(([k]) => detail.emergency_contact[k]).filter(Boolean).join(', ') || '—'}</dd>
        {detail.health_profile && <><dt>Blood group</dt><dd>{detail.blood_group ?? '—'}</dd></>}
      </dl>
      {detail.missing_fields && detail.missing_fields.length > 0 && <Alert kind="info">Still to collect: {detail.missing_fields.map((f) => f.replaceAll('_', ' ')).join(', ')}.</Alert>}
      {canEdit && detail.email && !detail.email_verified && <Verify key={`e-${detail.id}`} channel="email" base={base} id={detail.id} onDone={onChange} />}
      {canEdit && detail.mobile && !detail.mobile_verified && <Verify key={`m-${detail.id}`} channel="mobile" base={base} id={detail.id} onDone={onChange} />}
      {canEdit && <LoginInvite key={`i-${detail.id}`} path={`${base}/${detail.id}`} patient={detail} onSent={onChange} />}
      {canEdit && <ContactEdit key={detail.id} path={`${base}/${detail.id}`} patient={detail} onSaved={onChange} />}
      {canUpload && (
        <section aria-label="Add a report">
          <h3>Add a lab or diagnostic report</h3>
          {uploaded === detail.id && <Alert kind="success">Report uploaded. The treating doctor can now review it.</Alert>}
          <ReportUpload key={detail.id} path={`${base}/${detail.id}/reports`} idPrefix="desk" extra={{ source: 'external_lab' }} onDone={() => setUploaded(detail.id)} />
        </section>
      )}
    </Modal>
  )
}

function NewPatient({ base, open, onClose, onDone }: { base: string; open: boolean; onClose: () => void; onDone: (d: Detail) => void }) {
  const [f, setF] = useState(EMPTY)
  const [err, setErr] = useState('')
  const [dups, setDups] = useState<{ strong: boolean; items: Match[] } | null>(null)
  const [distinct, setDistinct] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(''); setDups(null)
    try {
      const d = await post<Detail>(base, { ...f, last_name: f.last_name || null, mobile: f.mobile || null, confirm_distinct: distinct })
      setF(EMPTY); setDistinct(false); onDone(d)
    } catch (x) {
      if (x instanceof ApiError && (x.code === 'duplicate_patient' || x.code === 'possible_duplicate')) {
        setDups({ strong: x.code === 'duplicate_patient', items: (x.details as Match[]) ?? [] })
      }
      setErr((x as Error).message)
    }
  }
  const registerExisting = async (m: Match) => { onDone(await post<Detail>(`${base}/register-existing`, { patient_id: m.patient_id })) }

  return (
    <Modal title="Register new patient" open={open} onClose={onClose}>
      <form onSubmit={submit}>
        {err && <Alert kind="error">{err}</Alert>}
        {dups?.items.map((m) => (
          <p key={m.patient_id}>{m.name_masked}, born {m.birth_year}, mobile {m.mobile_masked ?? '—'}{' '}
            <Button type="button" variant="secondary" onClick={() => registerExisting(m)}>Register this patient here</Button></p>
        ))}
        {dups && !dups.strong && <label><input type="checkbox" checked={distinct} onChange={(e) => setDistinct(e.target.checked)} /> This is a different person</label>}
        <FormField id="n-first" label="First name" required value={f.first_name} onChange={(e) => setF({ ...f, first_name: e.target.value })} />
        <FormField id="n-last" label="Last name" value={f.last_name} onChange={(e) => setF({ ...f, last_name: e.target.value })} />
        <FormField id="n-dob" label="Date of birth" type="date" required value={f.date_of_birth} onChange={(e) => setF({ ...f, date_of_birth: e.target.value })} />
        <div style={{ marginBottom: '1rem' }}>
          <label htmlFor="n-gender"><strong>Gender</strong></label><br />
          <select id="n-gender" value={f.gender} onChange={(e) => setF({ ...f, gender: e.target.value })}>
            <option value="female">Female</option><option value="male">Male</option><option value="other">Other</option><option value="undisclosed">Prefer not to say</option>
          </select>
        </div>
        <FormField id="n-mobile" label="Mobile" type="tel" value={f.mobile} onChange={(e) => setF({ ...f, mobile: e.target.value })} />
        <Button type="submit">Register</Button>
      </form>
    </Modal>
  )
}

function FindExisting({ base, open, onClose, onDone }: { base: string; open: boolean; onClose: () => void; onDone: (d: Detail) => void }) {
  const [f, setF] = useState({ patient_number: '', mobile: '', date_of_birth: '' })
  const [matches, setMatches] = useState<Match[] | null>(null)
  const [err, setErr] = useState('')
  const find = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try {
      setMatches(await post<Match[]>(`${base}/lookup`, f.patient_number ? { patient_number: f.patient_number } : { mobile: f.mobile, date_of_birth: f.date_of_birth || null }))
    } catch (x) { setErr((x as Error).message) }
  }
  const register = async (m: Match) => { try { onDone(await post<Detail>(`${base}/register-existing`, { patient_id: m.patient_id })) } catch (x) { setErr((x as Error).message) } }
  return (
    <Modal title="Find existing patient" open={open} onClose={onClose}>
      <form onSubmit={find}>
        {err && <Alert kind="error">{err}</Alert>}
        <p>Enter the patient ID, <em>or</em> both mobile number and date of birth.</p>
        <FormField id="f-num" label="Patient ID (MFP-…)" value={f.patient_number} onChange={(e) => setF({ ...f, patient_number: e.target.value })} />
        <FormField id="f-mob" label="Mobile" type="tel" value={f.mobile} onChange={(e) => setF({ ...f, mobile: e.target.value })} />
        <FormField id="f-dob" label="Date of birth" type="date" value={f.date_of_birth} onChange={(e) => setF({ ...f, date_of_birth: e.target.value })} />
        <Button type="submit">Find</Button>
      </form>
      {matches && (matches.length === 0 ? <p>No match found.</p> : matches.map((m) => (
        <p key={m.patient_id}>{m.name_masked}, born {m.birth_year}, mobile {m.mobile_masked ?? '—'}{' '}
          <Button variant="secondary" onClick={() => register(m)}>Register at this clinic</Button></p>
      )))}
    </Modal>
  )
}

function Verify({ channel, base, id, onDone }: { channel: 'email' | 'mobile'; base: string; id: string; onDone: (d: Detail) => void }) {
  const [sent, setSent] = useState(false)
  const [code, setCode] = useState('')
  const [err, setErr] = useState('')
  const [hint, setHint] = useState('')
  const send = async () => {
    setErr('')
    try { const r = await post<{ message: string; dev_code?: string }>(`${base}/${id}/verify/request`, { channel }); setSent(true); setHint(channel === 'mobile' && r.dev_code ? `No text message service is set up, so nothing was sent. Development code: ${r.dev_code}` : r.message) }
    catch (x) { setErr((x as Error).message) }
  }
  const confirm = async () => {
    setErr('')
    try { onDone(await post<Detail>(`${base}/${id}/verify/confirm`, { channel, code })) } catch (x) { setErr((x as Error).message) }
  }
  return (
    <section aria-label={`Verify ${channel}`} style={{ margin: '.75rem 0' }}>
      {err && <Alert kind="error">{err}</Alert>}
      {!sent ? <Button variant="secondary" onClick={send}>{channel === 'email' ? 'Email a verification code' : 'Text a verification code'}</Button> : (
        <div style={{ display: 'flex', gap: '.5rem', alignItems: 'end' }}>
          <FormField id={`v-code-${channel}`} label="Code the patient received" value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" maxLength={6} />
          <div style={{ marginBottom: '1rem' }}><Button onClick={confirm} disabled={code.length !== 6}>Verify</Button></div>
          {hint && <small>{hint}</small>}
        </div>
      )}
    </section>
  )
}
