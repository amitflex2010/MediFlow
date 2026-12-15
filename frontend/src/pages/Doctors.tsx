import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Button, FormField, Loading, Modal, Table } from '../components/ui'
import { post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useLoad } from '../lib/useLoad'

export interface DoctorRow {
  id: string; full_name: string; verified: boolean; experience_years: number | null
  specializations: { id: string; name: string; is_primary: boolean }[]
  clinics: { clinic_id: string; consultation_fee: string; status: string }[]
}
interface Clinic { id: string; name: string }
interface Spec { id: string; name: string }

export function Doctors() {
  const { can } = useAuth()
  const clinics = useLoad<Clinic[]>('/clinics')
  const specs = useLoad<Spec[]>('/specializations')
  const [filters, setFilters] = useState({ q: '', clinic_id: '', specialization_id: '' })
  const qs = new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString()
  const doctors = useLoad<DoctorRow[]>(`/doctors${qs ? `?${qs}` : ''}`)
  const [open, setOpen] = useState(false)
  const [msg, setMsg] = useState('')
  const clinicName = (id: string) => clinics.data?.find((c) => c.id === id)?.name ?? '—'

  return (
    <>
      <h1>Doctors</h1>
      {msg && <Alert kind="success">{msg}</Alert>}
      {doctors.error && <Alert kind="error">{doctors.error}</Alert>}
      <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', alignItems: 'end' }}>
        <FormField id="d-q" label="Search by name" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
        <div style={{ marginBottom: '1rem' }}>
          <label htmlFor="d-clinic"><strong>Clinic</strong></label><br />
          <select id="d-clinic" value={filters.clinic_id} onChange={(e) => setFilters({ ...filters, clinic_id: e.target.value })}>
            <option value="">All</option>{clinics.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </div>
        <div style={{ marginBottom: '1rem' }}>
          <label htmlFor="d-spec"><strong>Specialization</strong></label><br />
          <select id="d-spec" value={filters.specialization_id} onChange={(e) => setFilters({ ...filters, specialization_id: e.target.value })}>
            <option value="">All</option>{specs.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </div>
        {can('doctor:manage') && <div style={{ marginBottom: '1rem' }}><Button onClick={() => setOpen(true)}>Add doctor</Button></div>}
      </div>
      {doctors.loading && !doctors.data ? <Loading /> : (
        <Table rows={doctors.data ?? []} rowKey={(d) => d.id} empty="No doctors match" columns={[
          { header: 'Name', cell: (d) => <Link to={`/doctors/${d.id}`}>{d.full_name}</Link> },
          { header: 'Specializations', cell: (d) => d.specializations.map((s) => s.name).join(', ') || '—' },
          { header: 'Clinics (fee)', cell: (d) => d.clinics.map((c) => `${clinicName(c.clinic_id)} ₹${c.consultation_fee}${c.status !== 'active' ? ' (inactive)' : ''}`).join('; ') },
          { header: 'Verification', cell: (d) => (d.verified ? 'Verified' : 'Not verified') },
        ]} />
      )}
      <AddDoctor open={open} clinics={clinics.data ?? []} specs={specs.data ?? []} onClose={() => setOpen(false)}
        onDone={(m) => { setOpen(false); setMsg(m); doctors.reload() }} />
    </>
  )
}

function AddDoctor({ open, clinics, specs, onClose, onDone }: { open: boolean; clinics: Clinic[]; specs: Spec[]; onClose: () => void; onDone: (m: string) => void }) {
  const [f, setF] = useState({ full_name: '', email: '', phone: '', council: '', number: '', spec: '', clinic_id: '', fee: '0' })
  const [err, setErr] = useState('')
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try {
      const r = await post<{ activation_token?: string }>('/doctors', {
        full_name: f.full_name, email: f.email, phone: f.phone || null,
        registration: f.council && f.number ? { council: f.council, number: f.number } : null,
        specializations: f.spec ? [{ specialization_id: f.spec, is_primary: true }] : [],
        clinics: [{ clinic_id: f.clinic_id, consultation_fee: f.fee }],
      })
      onDone(r.activation_token ? `Doctor added. Activation link (development only): ${location.origin}/activate?token=${r.activation_token}` : 'Doctor added; an invitation will be sent.')
    } catch (x) { setErr((x as Error).message) }
  }

  return (
    <Modal title="Add doctor" open={open} onClose={onClose}>
      <form onSubmit={submit}>
        {err && <Alert kind="error">{err}</Alert>}
        <FormField id="ad-name" label="Full name" required minLength={2} value={f.full_name} onChange={set('full_name')} />
        <FormField id="ad-email" label="Email" type="email" required value={f.email} onChange={set('email')} />
        <FormField id="ad-phone" label="Phone" value={f.phone} onChange={set('phone')} />
        <FormField id="ad-council" label="Registration council" value={f.council} onChange={set('council')} />
        <FormField id="ad-number" label="Registration number" value={f.number} onChange={set('number')} />
        <div style={{ marginBottom: '1rem' }}>
          <label htmlFor="ad-spec"><strong>Primary specialization</strong></label><br />
          <select id="ad-spec" value={f.spec} onChange={set('spec')}><option value="">None</option>{specs.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        </div>
        <div style={{ marginBottom: '1rem' }}>
          <label htmlFor="ad-clinic"><strong>Clinic</strong></label><br />
          <select id="ad-clinic" required value={f.clinic_id} onChange={set('clinic_id')}><option value="">Select a clinic</option>{clinics.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        </div>
        <FormField id="ad-fee" label="Consultation fee (₹)" type="number" min="0" step="0.01" required value={f.fee} onChange={set('fee')} />
        <Button type="submit">Add doctor</Button>
      </form>
    </Modal>
  )
}
