import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Button, EmptyState, FormField, Loading, Modal } from '../components/ui'
import { Avatar, Card, PageHead } from '../components/portal'
import { ProfileSelect, type Profile } from '../components/ProfileSelect'
import { SlotPicker, type Slot } from '../components/SlotPicker'
import { post } from '../lib/api'
import { useLoad } from '../lib/useLoad'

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

  const steps = (at: number) => (
    <ol className="steps" aria-label="Booking steps">
      {['Find a doctor', 'Choose a time', 'Confirm'].map((label, i) => <li key={label} aria-current={i === at ? 'step' : undefined} className={i < at ? 'done' : undefined}>{label}</li>)}
    </ol>
  )

  if (done) {
    return (
      <>
        <PageHead icon="tick" title={done.status === 'requested' ? 'Request sent' : 'Appointment confirmed'} />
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
      <PageHead icon="add" title="Book an appointment" />
      {steps(!doc ? 0 : !slot ? 1 : 2)}
      {err && <Alert kind="error">{err}</Alert>}
      {!doc ? (
        <>
          <form onSubmit={search} className="toolbar">
            <FormField id="bk-q" label="Doctor name" value={q} onChange={(e) => setQ(e.target.value)} />
            <FormField id="bk-city" label="City" value={city} onChange={(e) => setCity(e.target.value)} />
            <div><label className="field-label" htmlFor="bk-spec">Specialization</label>
              <select id="bk-spec" value={spec} onChange={(e) => setSpec(e.target.value)}><option value="">All</option>{filters.data?.specializations.map((s) => <option key={s}>{s}</option>)}</select></div>
            <div><label className="field-label" htmlFor="bk-clinic">Clinic</label>
              <select id="bk-clinic" value={at} onChange={(e) => setAt(e.target.value)}><option value="">All</option>{filters.data?.clinics.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
            <div><Button type="submit">Search</Button></div>
          </form>
          {docs.error && <Alert kind="error">{docs.error}</Alert>}
          {docs.loading ? <Loading /> : !docs.data?.length ? <EmptyState title="No doctors found" hint="Try a different name, city or specialization." /> : (
            <div className="cards fill">
              {docs.data.map((d) => (
                <article key={d.id} className="card doctor" aria-label={d.full_name}>
                  <div className="doctor-top">
                    <Avatar name={d.full_name.replace(/^Dr\.? /, '')} large />
                    <div>
                      <h2>{d.full_name}</h2>
                      <small>{d.qualifications.map((x) => x.degree).join(', ')}{d.experience_years != null ? ` · ${d.experience_years} yrs` : ''}</small>
                      <button type="button" className="linklike" onClick={() => setProfile(d)}>View profile</button>
                    </div>
                  </div>
                  {d.specializations.length > 0 && <p className="chips">{d.specializations.map((s) => <span key={s}>{s}</span>)}</p>}
                  <ul className="rows">
                    {d.clinics.map((c) => (
                      <li key={c.clinic_id}>
                        <span className="row-main"><strong>{c.clinic_name}</strong><small>{c.city ? `${c.city} · ` : ''}₹{c.consultation_fee}</small></span>
                        <Button variant="secondary" onClick={() => choose(d, c)}>Choose</Button>
                      </li>
                    ))}
                  </ul>
                </article>
              ))}
            </div>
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
        <section className="stack">
          <div className="card person">
            <Avatar name={doc.full_name.replace(/^Dr\.? /, '')} large />
            <div style={{ flex: '1 1 14rem' }}>
              <h2>{doc.full_name}</h2>
              <p className="muted" style={{ margin: 0 }}>{clinic?.clinic_name} · ₹{clinic?.consultation_fee}</p>
            </div>
            <Button variant="secondary" onClick={() => setDoc(null)}>Change doctor</Button>
          </div>
          {clinic?.requires_approval && <Alert kind="info">This doctor's clinic confirms each request. You will see it as "requested" until then.</Alert>}
          <Card title="Who and when" icon="calendar">
            <ProfileSelect legend="Appointment for" profiles={profiles.data ?? []} value={patientId} onChange={setPatient} />
            {clinic && clinic.consultation_types.length > 1 && (
              <div style={{ marginBottom: '1rem' }}><label className="field-label" htmlFor="bk-type">Type</label>
                <select id="bk-type" value={ctype} onChange={(e) => { setCtype(e.target.value); setSlot(null) }}>
                  {clinic.consultation_types.map((t) => <option key={t} value={t}>{t.replaceAll('_', ' ')}</option>)}
                </select></div>
            )}
            <SlotPicker doctorId={doc.id} clinicId={clinicId} ctype={ctype} discover picked={slot?.start_at} onPick={setSlot} />
          </Card>
          {slot && (
            <Card title="Confirm your visit" icon="check">
              <div className="form-grid">
                <FormField id="bk-reason" label="Reason for visit" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} />
                <FormField id="bk-symptoms" label="Symptoms (optional)" value={symptoms} onChange={(e) => setSymptoms(e.target.value)} maxLength={2000} />
              </div>
              <p className="chosen"><span>Selected: <strong>{slot.local_date} at {slot.local_start}</strong></span><Button onClick={confirm} disabled={busy || !patientId}>Confirm booking</Button></p>
            </Card>
          )}
        </section>
      )}
    </>
  )
}
