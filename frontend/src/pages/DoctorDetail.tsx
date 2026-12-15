import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Alert, Button, FormField, Loading, Table } from '../components/ui'
import { del, downloadFile, fetchBlob, patch, post, put, upload } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useLoad } from '../lib/useLoad'

interface Doc { id: string; kind: string; filename: string; size_bytes: number }
interface Assoc { clinic_id: string; status: string; consultation_fee: string; follow_up_fee: string; slot_duration_minutes: number; consultation_types: string[] }
interface Detail {
  id: string; full_name: string; qualifications: { degree: string; institution?: string; year?: number }[]
  experience_years: number | null; bio: string | null; verified: boolean; has_photo: boolean
  specializations: { id: string; name: string; is_primary: boolean }[]; clinics: Assoc[]
  email?: string; phone?: string | null; registration?: { council: string; number: string; year?: number } | null
  verification_status?: string; verification_notes?: string | null; documents?: Doc[]
}
interface Clinic { id: string; name: string }
interface Spec { id: string; name: string }

/** selfMode: the signed-in doctor's own profile; otherwise /doctors/:id from the route. */
export function DoctorDetail({ selfMode = false }: { selfMode?: boolean }) {
  const { id } = useParams()
  const { can } = useAuth()
  const path = selfMode ? '/me/doctor-profile' : `/doctors/${id}`
  const { data: d, error, loading, reload } = useLoad<Detail>(path)
  const clinics = useLoad<Clinic[]>('/clinics')
  const specs = useLoad<Spec[]>('/specializations')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [photo, setPhoto] = useState('')
  const admin = can('doctor:manage')
  const detailed = !!d?.documents
  const base = d ? `/doctors/${d.id}` : ''

  useEffect(() => {
    if (!d?.has_photo) { setPhoto(''); return }
    let url = ''
    fetchBlob(`/doctors/${d.id}/photo`).then((b) => { url = URL.createObjectURL(b); setPhoto(url) }).catch(() => setPhoto(''))
    return () => { if (url) URL.revokeObjectURL(url) }
  }, [d?.id, d?.has_photo])

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setErr(''); setMsg('')
    try { await fn(); setMsg(ok); reload() } catch (x) { setErr((x as Error).message) }
  }
  const clinicName = (cid: string) => clinics.data?.find((c) => c.id === cid)?.name ?? cid

  if (loading && !d) return <Loading />
  if (!d) return <Alert kind="error">{error || 'Doctor not found'}</Alert>

  return (
    <>
      <h1>{d.full_name}</h1>
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || error) && <Alert kind="error">{err || error}</Alert>}
      <div style={{ display: 'flex', gap: '1.5rem', flexWrap: 'wrap' }}>
        {photo ? <img src={photo} alt={`Photo of ${d.full_name}`} width={120} height={120} style={{ objectFit: 'cover', borderRadius: 8 }} /> : null}
        <div>
          <p><strong>{d.verified ? 'Verified' : 'Not verified'}</strong>{d.experience_years != null ? ` · ${d.experience_years} years' experience` : ''}</p>
          <p>{d.specializations.map((s) => s.name + (s.is_primary ? ' (primary)' : '')).join(', ') || 'No specializations'}</p>
          <p>{d.qualifications.map((q) => q.degree).join(', ')}</p>
          {d.bio && <p>{d.bio}</p>}
        </div>
      </div>

      {detailed && (
        <section aria-label="Credentials">
          <h2>Credentials</h2>
          <p>{d.email}{d.phone ? ` · ${d.phone}` : ''}</p>
          <p>Registration: {d.registration ? `${d.registration.council} – ${d.registration.number}` : 'not provided'} · Status: <strong>{d.verification_status}</strong>{d.verification_notes ? ` (${d.verification_notes})` : ''}</p>
          {admin && !selfMode && (
            <p>
              <Button onClick={() => run(() => post(`${base}/verification`, { status: 'verified' }), 'Marked verified.')}>Mark verified</Button>{' '}
              <Button variant="secondary" onClick={() => run(() => post(`${base}/verification`, { status: 'rejected', notes: 'Rejected by admin' }), 'Marked rejected.')}>Reject</Button>
            </p>
          )}
          {selfMode && d.verification_status !== 'verified' && (
            <Button variant="secondary" onClick={() => run(() => post('/me/doctor-profile/submit-verification'), 'Submitted for verification.')}>Submit for verification</Button>
          )}
        </section>
      )}

      <p><Link to={selfMode ? '/my/schedule' : `/doctors/${d.id}/schedule`}>Schedule and availability</Link></p>

      <h2>Clinics</h2>
      <Table rows={d.clinics} rowKey={(c) => c.clinic_id} empty="Not associated with any clinic" columns={[
        { header: 'Clinic', cell: (c) => clinicName(c.clinic_id) },
        { header: 'Fee / follow-up', cell: (c) => `₹${c.consultation_fee} / ₹${c.follow_up_fee}` },
        { header: 'Slot', cell: (c) => `${c.slot_duration_minutes} min` },
        { header: 'Types', cell: (c) => c.consultation_types.join(', ').replaceAll('_', ' ') },
        { header: 'Status', cell: (c) => c.status },
        ...(admin && !selfMode ? [{ header: 'Actions', cell: (c: Assoc) => <ClinicEditor a={c} onSave={(cfg) => run(() => put(`${base}/clinics/${c.clinic_id}`, cfg), 'Clinic settings saved.')} /> }] : []),
      ]} />
      {admin && !selfMode && <AddClinic existing={d.clinics.map((c) => c.clinic_id)} clinics={clinics.data ?? []} onAdd={(cid, fee) => run(() => put(`${base}/clinics/${cid}`, { consultation_fee: fee }), 'Clinic added.')} />}

      {admin && !selfMode && (
        <SpecEditor specs={specs.data ?? []} current={d.specializations} onSave={(links) => run(() => put(`${base}/specializations`, links), 'Specializations saved.')} />
      )}

      {detailed && (
        <>
          <h2>Documents</h2>
          <Table rows={d.documents ?? []} rowKey={(x) => x.id} empty="No documents uploaded" columns={[
            { header: 'File', cell: (x) => <button onClick={() => downloadFile(`${base}/documents/${x.id}`, x.filename)} style={{ all: 'unset', cursor: 'pointer', color: 'var(--c-primary)', textDecoration: 'underline' }}>{x.filename}</button> },
            { header: 'Type', cell: (x) => x.kind.replaceAll('_', ' ') },
            { header: 'Size', cell: (x) => `${Math.ceil(x.size_bytes / 1024)} KB` },
            { header: 'Actions', cell: (x) => <Button variant="secondary" onClick={() => run(() => del(`${base}/documents/${x.id}`), 'Document deleted.')}>Delete</Button> },
          ]} />
          <Uploader label="Upload document (PDF, JPEG or PNG, max 5 MB)" withKind onUpload={(form) => run(() => upload(`${base}/documents`, form), 'Document uploaded.')} />
          <Uploader label="Profile photo (JPEG or PNG)" onUpload={(form) => run(() => upload(`${base}/photo`, form, 'PUT'), 'Photo updated.')} />
          {selfMode && <ProfileEditor d={d} onSave={(body) => run(() => patch('/doctors/' + d.id, body), 'Profile saved.')} />}
        </>
      )}
    </>
  )
}

function ClinicEditor({ a, onSave }: { a: Assoc; onSave: (cfg: object) => void }) {
  const [fee, setFee] = useState(a.consultation_fee)
  return (
    <span style={{ display: 'inline-flex', gap: '.25rem', alignItems: 'center' }}>
      <label className="sr-only" htmlFor={`fee-${a.clinic_id}`} style={{ position: 'absolute', left: -9999 }}>Consultation fee</label>
      <input id={`fee-${a.clinic_id}`} type="number" min="0" step="0.01" value={fee} onChange={(e) => setFee(e.target.value)} style={{ width: 90 }} />
      <Button variant="secondary" onClick={() => onSave({ ...a, consultation_fee: fee })}>Save fee</Button>
      <Button variant="secondary" onClick={() => onSave({ ...a, status: a.status === 'active' ? 'inactive' : 'active' })}>{a.status === 'active' ? 'Deactivate' : 'Activate'}</Button>
    </span>
  )
}

function AddClinic({ existing, clinics, onAdd }: { existing: string[]; clinics: Clinic[]; onAdd: (id: string, fee: string) => void }) {
  const [cid, setCid] = useState('')
  const [fee, setFee] = useState('0')
  const options = clinics.filter((c) => !existing.includes(c.id))
  if (options.length === 0) return null
  return (
    <div style={{ display: 'flex', gap: '.5rem', alignItems: 'end', marginTop: '1rem' }}>
      <div><label htmlFor="add-clinic"><strong>Add to clinic</strong></label><br />
        <select id="add-clinic" value={cid} onChange={(e) => setCid(e.target.value)}><option value="">Select</option>{options.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
      <FormField id="add-fee" label="Fee (₹)" type="number" min="0" value={fee} onChange={(e) => setFee(e.target.value)} />
      <div style={{ marginBottom: '1rem' }}><Button disabled={!cid} onClick={() => onAdd(cid, fee)}>Add</Button></div>
    </div>
  )
}

function SpecEditor({ specs, current, onSave }: { specs: Spec[]; current: { id: string; is_primary: boolean }[]; onSave: (l: object[]) => void }) {
  const [picked, setPicked] = useState<string[]>(current.map((c) => c.id))
  const [primary, setPrimary] = useState(current.find((c) => c.is_primary)?.id ?? '')
  const toggle = (id: string) => setPicked(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id])
  return (
    <fieldset style={{ marginTop: '1rem' }}>
      <legend><strong>Specializations</strong></legend>
      {specs.map((s) => (
        <label key={s.id} style={{ display: 'inline-block', marginRight: '1rem' }}>
          <input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} /> {s.name}
          {picked.includes(s.id) && <> <input type="radio" name="primary-spec" aria-label={`${s.name} is primary`} checked={primary === s.id} onChange={() => setPrimary(s.id)} /> primary</>}
        </label>
      ))}
      <p><Button variant="secondary" onClick={() => onSave(picked.map((id) => ({ specialization_id: id, is_primary: id === primary })))}>Save specializations</Button></p>
    </fieldset>
  )
}

function Uploader({ label, withKind, onUpload }: { label: string; withKind?: boolean; onUpload: (f: FormData) => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [kind, setKind] = useState('registration_certificate')
  const submit = (e: FormEvent) => {
    e.preventDefault(); if (!file) return
    const form = new FormData(); form.append('file', file); if (withKind) form.append('kind', kind)
    onUpload(form); setFile(null); (e.target as HTMLFormElement).reset()
  }
  const id = label.replace(/\W+/g, '-')
  return (
    <form onSubmit={submit} style={{ display: 'flex', gap: '.5rem', alignItems: 'end', margin: '.75rem 0', flexWrap: 'wrap' }}>
      <div><label htmlFor={id}><strong>{label}</strong></label><br /><input id={id} type="file" accept="application/pdf,image/jpeg,image/png" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
      {withKind && (
        <div><label htmlFor={`${id}-kind`}>Type</label><br />
          <select id={`${id}-kind`} value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="registration_certificate">Registration certificate</option><option value="degree">Degree</option><option value="id_proof">ID proof</option><option value="other">Other</option>
          </select></div>
      )}
      <Button type="submit" disabled={!file}>Upload</Button>
    </form>
  )
}

function ProfileEditor({ d, onSave }: { d: Detail; onSave: (b: object) => void }) {
  const [bio, setBio] = useState(d.bio ?? '')
  const [exp, setExp] = useState(String(d.experience_years ?? ''))
  const [council, setCouncil] = useState(d.registration?.council ?? '')
  const [number, setNumber] = useState(d.registration?.number ?? '')
  return (
    <section aria-label="Edit profile" style={{ maxWidth: 480 }}>
      <h2>Edit my profile</h2>
      <FormField id="pe-bio" label="Bio" value={bio} onChange={(e) => setBio(e.target.value)} />
      <FormField id="pe-exp" label="Years of experience" type="number" min="0" value={exp} onChange={(e) => setExp(e.target.value)} />
      <FormField id="pe-council" label="Registration council" value={council} onChange={(e) => setCouncil(e.target.value)} />
      <FormField id="pe-number" label="Registration number" value={number} onChange={(e) => setNumber(e.target.value)} />
      <Button onClick={() => onSave({ bio: bio || null, experience_years: exp ? Number(exp) : null, ...(council && number ? { registration: { council, number } } : {}) })}>Save profile</Button>
    </section>
  )
}


