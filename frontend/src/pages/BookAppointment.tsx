import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Button, FormField, Loading, Modal, Table } from '../components/ui'
import { SlotPicker, type Slot } from '../components/SlotPicker'
import { post } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Profile { id: string; first_name: string; last_name: string | null; relationship: string }
interface DClinic { clinic_id: string; clinic_name: string; city: string | null; consultation_fee: string; consultation_types: string[]; requires_approval: boolean }
interface Doc { id: string; full_name: string; specializations: string[]; experience_years: number | null; qualifications: { degree: string }[]; bio: string | null; clinics: DClinic[] }
interface Booked { reference: string; status: string; start_at: string; clinic_name: string; doctor_name: string }

/** Patient booking journey: who is it for, which doctor, which slot, why. */
export function BookAppointment() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [q, setQ] = useState('')
  const [city, setCity] = useState('')
  const [applied, setApplied] = useState('')
  const [spec, setSpec] = useState('')
  const [at, setAt] = useState('')
  const filters = useLoad<{ specializations: string[]; clinics: { id: string; name: string }[] }>('/discover/filters')
  const query = new URLSearchParams(applied)
  if (spec) query.set('specialization', spec)
  if (at) query.set('clinic_id', at)
  const docs = useLoad<Doc[]>(`/discover/doctors?${query}`)
  const [patient, setPatient] = useState('')
  const [doc, setDoc] = useState<Doc | null>(null)
  const [clinicId, setClinicId] = useState('')
  const [ctype, setCtype] = useState('in_person')
  const [slot, setSlot] = useState<Slot | null>(null)
  const [reason, setReason] = useState('')
  const [symptoms, setSymptoms] = useState('')
  const [err, setErr] = useState('')
  const [done, setDone] = useState<Booked | null>(null)
  const [busy, setBusy] = useState(false)
  const [profile, setProfile] = useState<Doc | null>(null)

  const search = (e: FormEvent) => {
    e.preventDefault()
    const p = new URLSearchParams()
    if (q) p.set('q', q)
    if (city) p.set('city', city)
    setApplied(p.toString())
  }
  const choose = (d: Doc, c: DClinic) => { setDoc(d); setClinicId(c.clinic_id); setCtype(c.consultation_types[0] ?? 'in_person'); setSlot(null); setErr('') }
  const clinic = doc?.clinics.find((c) => c.clinic_id === clinicId)
  const patientId = patient || profiles.data?.[0]?.id || ''

  const confirm = async () => {
    if (!doc || !slot || !patientId) return
    setBusy(true); setErr('')
    try {
      setDone(await post<Booked>('/appointments', { patient_id: patientId, doctor_id: doc.id, clinic_id: clinicId, start_at: slot.start_at, consultation_type: ctype, reason: reason || null, symptoms: symptoms || null }))
    } catch (x) { setErr((x as Error).message); setSlot(null) } finally { setBusy(false) }
  }

  if (done) {
    return (
      <>
        <h1>{done.status === 'requested' ? 'Request sent' : 'Appointment confirmed'}</h1>
        <Alert kind="success">
          Reference <strong>{done.reference}</strong>: {done.doctor_name} at {done.clinic_name}, {new Date(done.start_at).toLocaleString()}.
          {done.status === 'requested' && ' The clinic will confirm your request.'}
        </Alert>
        <p><Link to="/my/appointments">View my appointments</Link></p>
      </>
    )
  }

  return (
    <>
      <h1>Book an appointment</h1>
      {err && <Alert kind="error">{err}</Alert>}
      {!doc ? (
        <>
          <form onSubmit={search} style={{ display: 'flex', gap: '.5rem', alignItems: 'end', flexWrap: 'wrap' }}>
            <FormField id="bk-q" label="Doctor name" value={q} onChange={(e) => setQ(e.target.value)} />
            <FormField id="bk-city" label="City" value={city} onChange={(e) => setCity(e.target.value)} />
            <div style={{ marginBottom: '1rem' }}><Button type="submit">Search</Button></div>
            <div style={{ marginBottom: '1rem' }}><label htmlFor="bk-spec"><strong>Specialization</strong></label><br />
              <select id="bk-spec" value={spec} onChange={(e) => setSpec(e.target.value)}><option value="">All</option>{filters.data?.specializations.map((s) => <option key={s}>{s}</option>)}</select></div>
            <div style={{ marginBottom: '1rem' }}><label htmlFor="bk-clinic"><strong>Clinic</strong></label><br />
              <select id="bk-clinic" value={at} onChange={(e) => setAt(e.target.value)}><option value="">All</option>{filters.data?.clinics.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
          </form>
          {docs.loading ? <Loading /> : (
            <Table rows={docs.data ?? []} rowKey={(d) => d.id} empty="No doctors found" columns={[
              { header: 'Doctor', cell: (d) => <><strong>{d.full_name}</strong><br />{d.qualifications.map((x) => x.degree).join(', ')}{d.experience_years != null ? ` · ${d.experience_years} yrs` : ''}<br /><Button variant="secondary" onClick={() => setProfile(d)}>View profile</Button></> },
              { header: 'Specialization', cell: (d) => d.specializations.join(', ') || '—' },
              { header: 'Clinics', cell: (d) => d.clinics.map((c) => (
                <div key={c.clinic_id} style={{ marginBottom: '.4rem' }}>
                  {c.clinic_name}{c.city ? `, ${c.city}` : ''} · ₹{c.consultation_fee}{' '}
                  <Button variant="secondary" onClick={() => choose(d, c)}>Choose</Button>
                </div>)) },
            ]} />
          )}
          <Modal title={profile?.full_name ?? ''} open={!!profile} onClose={() => setProfile(null)}>
            {profile && (
              <>
                <p>{profile.specializations.join(', ')}<br />{profile.qualifications.map((x) => x.degree).join(', ')}{profile.experience_years != null ? ` · ${profile.experience_years} years of experience` : ''}</p>
                {profile.bio && <p>{profile.bio}</p>}
                <h3>Where they consult</h3>
                <ul>{profile.clinics.map((c) => <li key={c.clinic_id}>{c.clinic_name}{c.city ? `, ${c.city}` : ''} · ₹{c.consultation_fee} · {c.consultation_types.map((t) => t.replaceAll('_', ' ')).join(', ')}{' '}<Button variant="secondary" onClick={() => { choose(profile, c); setProfile(null) }}>See times</Button></li>)}</ul>
              </>
            )}
          </Modal>
        </>
      ) : (
        <section>
          <p><strong>{doc.full_name}</strong> at {clinic?.clinic_name} (₹{clinic?.consultation_fee}) <Button variant="secondary" onClick={() => setDoc(null)}>Change doctor</Button></p>
          {clinic?.requires_approval && <Alert kind="info">This doctor's clinic confirms each request. You will see it as "requested" until then.</Alert>}
          <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', marginBottom: '.75rem' }}>
            <div><label htmlFor="bk-patient"><strong>Appointment for</strong></label><br />
              <select id="bk-patient" value={patientId} onChange={(e) => setPatient(e.target.value)}>
                {profiles.data?.map((p) => <option key={p.id} value={p.id}>{p.first_name} {p.last_name ?? ''} ({p.relationship})</option>)}
              </select></div>
            {clinic && clinic.consultation_types.length > 1 && (
              <div><label htmlFor="bk-type"><strong>Type</strong></label><br />
                <select id="bk-type" value={ctype} onChange={(e) => { setCtype(e.target.value); setSlot(null) }}>
                  {clinic.consultation_types.map((t) => <option key={t} value={t}>{t.replaceAll('_', ' ')}</option>)}
                </select></div>
            )}
          </div>
          <SlotPicker doctorId={doc.id} clinicId={clinicId} ctype={ctype} discover picked={slot?.start_at} onPick={setSlot} />
          {slot && (
            <div style={{ maxWidth: 520, marginTop: '1rem' }}>
              <FormField id="bk-reason" label="Reason for visit" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} />
              <FormField id="bk-symptoms" label="Symptoms (optional)" value={symptoms} onChange={(e) => setSymptoms(e.target.value)} maxLength={2000} />
              <p>Selected: <strong>{slot.local_date} at {slot.local_start}</strong></p>
              <Button onClick={confirm} disabled={busy || !patientId}>Confirm booking</Button>
            </div>
          )}
        </section>
      )}
    </>
  )
}
