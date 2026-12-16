import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Button, FormField, Table } from '../components/ui'
import { SlotPicker, type Slot } from '../components/SlotPicker'
import { api, post } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Clinic { id: string; name: string }
interface Hit { id: string; clinic_patient_number: string; name: string; age: number }
interface Doc { id: string; full_name: string; clinics: { clinic_id: string; status: string; consultation_types: string[] }[] }

/** Front-desk booking for a registered patient, including walk-ins. */
export function StaffBooking() {
  const clinics = useLoad<Clinic[]>('/clinics')
  const [clinicId, setClinicId] = useState('')
  useEffect(() => { if (!clinicId && clinics.data?.length) setClinicId(clinics.data[0].id) }, [clinics.data, clinicId])
  const doctors = useLoad<Doc[]>(`/doctors?clinic_id=${clinicId}`, !!clinicId)
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<Hit[]>([])
  const [patient, setPatient] = useState<Hit | null>(null)
  const [doctorId, setDoctorId] = useState('')
  const [source, setSource] = useState('receptionist')
  const [slot, setSlot] = useState<Slot | null>(null)
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const [done, setDone] = useState('')

  const search = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try { setHits(await api<Hit[]>(`/clinics/${clinicId}/patients?q=${encodeURIComponent(q)}`)) } catch (x) { setErr((x as Error).message) }
  }
  const doctor = doctors.data?.find((d) => d.id === doctorId)
  const ctype = doctor?.clinics.find((c) => c.clinic_id === clinicId)?.consultation_types[0] ?? 'in_person'

  const book = async () => {
    if (!patient || !slot) return
    setErr('')
    try {
      const a = await post<{ reference: string }>('/appointments', { patient_id: patient.id, doctor_id: doctorId, clinic_id: clinicId, start_at: slot.start_at, consultation_type: ctype, reason: reason || null, source })
      setDone(`Booked ${patient.name}: reference ${a.reference}.`); setSlot(null); setPatient(null); setHits([]); setReason('')
    } catch (x) { setErr((x as Error).message) }
  }

  return (
    <>
      <div className="page-head">
        <h1>Book for a patient</h1>
        <Link to="/appointments">Back to appointments</Link>
      </div>
      {done && <Alert kind="success">{done}</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      <div className="toolbar"><label htmlFor="sb-clinic"><strong>Clinic</strong></label>{' '}
        <select id="sb-clinic" value={clinicId} onChange={(e) => { setClinicId(e.target.value); setDoctorId(''); setSlot(null) }}>
          {clinics.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select></div>
      <section className="panel" aria-label="Patient">
      <h2>1. Patient</h2>
      {patient ? (
        <p className="chosen"><span><strong>{patient.name}</strong> ({patient.clinic_patient_number})</span> <Button variant="secondary" onClick={() => setPatient(null)}>Change</Button></p>
      ) : (
        <>
          <form onSubmit={search} style={{ display: 'flex', gap: '.5rem', alignItems: 'end' }}>
            <FormField id="sb-q" label="Search patient" value={q} onChange={(e) => setQ(e.target.value)} minLength={3} required />
            <div style={{ marginBottom: '1rem' }}><Button type="submit">Search</Button></div>
          </form>
          <Table rows={hits} rowKey={(h) => h.id} empty="Search for a registered patient (new patients are registered under Patients)" columns={[
            { header: 'Clinic no.', cell: (h) => h.clinic_patient_number },
            { header: 'Name', cell: (h) => h.name },
            { header: 'Age', cell: (h) => h.age },
            { header: '', cell: (h) => <Button variant="secondary" onClick={() => setPatient(h)}>Select</Button> },
          ]} />
        </>
      )}
      </section>
      <section className="panel" aria-label="Doctor and time">
      <h2>2. Doctor and time</h2>
      <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', marginBottom: '1rem' }}>
        <div><label htmlFor="sb-doctor">Doctor</label><br />
          <select id="sb-doctor" value={doctorId} onChange={(e) => { setDoctorId(e.target.value); setSlot(null) }}>
            <option value="">Select</option>{doctors.data?.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
          </select></div>
        <div><label htmlFor="sb-source">Booking source</label><br />
          <select id="sb-source" value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="receptionist">Front desk</option><option value="phone">Phone</option><option value="walk_in">Walk-in (current slot)</option>
          </select></div>
      </div>
      {doctorId && <SlotPicker key={`${doctorId}-${source}`} doctorId={doctorId} clinicId={clinicId} ctype={ctype} discover={false} picked={slot?.start_at} onPick={setSlot} />}
      {source === 'walk_in' && <p>For a walk-in choose the slot that is happening now; the patient is checked in straight away.</p>}
      {slot && patient && (
        <div style={{ maxWidth: 520 }}>
          <FormField id="sb-reason" label="Reason for visit" value={reason} onChange={(e) => setReason(e.target.value)} />
          <Button onClick={book}>Book {slot.local_date} {slot.local_start}</Button>
        </div>
      )}
      </section>
    </>
  )
}
