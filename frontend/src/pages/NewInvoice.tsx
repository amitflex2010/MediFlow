import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useClinic } from '../components/ClinicSelect'
import { Alert, Button, FormField } from '../components/ui'
import { api, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { money, newKey } from '../lib/money'
import { useLoad } from '../lib/useLoad'

interface Appt { id: string; patient_name: string; doctor_name: string; start_at: string; status: string; timezone: string }
interface Hit { id: string; clinic_patient_number: string; name: string }
interface Service { id: string; name: string; price: string; tax_rate: string }
interface Billable { reference: string; patient_name: string; doctor_name: string; consultation_fee: string; follow_up_fee: string; invoice_number: string | null }
interface Options { services: Service[]; appointment: Billable | null }

const today = () => new Date().toLocaleDateString('en-CA')

/** A bill for a visit, or for services alone. Prices come from the doctor's fee and the price list. */
export function NewInvoice() {
  const [params] = useSearchParams()
  const { clinicId, select, error } = useClinic(params.get('clinic') ?? '')
  return (
    <>
      <p><Link to="/billing">Back to billing</Link></p>
      <h1>New invoice</h1>
      {error && <Alert kind="error">{error}</Alert>}
      {select}
      {clinicId && <Form key={clinicId} clinicId={clinicId} appointment={clinicId === params.get('clinic') ? params.get('appointment') ?? '' : ''} />}
    </>
  )
}

function Form({ clinicId, appointment }: { clinicId: string; appointment: string }) {
  const { can } = useAuth()
  const navigate = useNavigate()
  const [appointmentId, setAppointmentId] = useState(appointment)
  const [patient, setPatient] = useState<Hit | null>(null)
  const [date, setDate] = useState(today)
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<Hit[]>([])
  const visits = useLoad<Appt[]>(`/appointments?clinic_id=${clinicId}&from_date=${date}&to_date=${date}`, !appointmentId && !patient && !!date)
  const options = useLoad<Options>(`/billing/options?clinic_id=${clinicId}${appointmentId ? `&appointment_id=${appointmentId}` : ''}`)
  const [fee, setFee] = useState('consultation')
  const [qty, setQty] = useState<Record<string, number>>({})
  const [off, setOff] = useState<Record<string, string>>({})
  const [why, setWhy] = useState('')
  const [key] = useState(newKey)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const a = appointmentId ? options.data?.appointment : null
  const chargeFee = !!a && !a.invoice_number && fee !== ''
  const items = (options.data?.services ?? []).filter((s) => qty[s.id] > 0)
  const discounted = (chargeFee && Number(off.fee) > 0) || items.some((s) => Number(off[s.id]) > 0)

  const search = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try { setHits(await api<Hit[]>(`/clinics/${clinicId}/patients?q=${encodeURIComponent(q)}`)) } catch (x) { setErr((x as Error).message) }
  }
  const issue = async () => {
    setBusy(true); setErr('')
    try {
      const made = await post<{ id: string }>('/invoices', {
        clinic_id: clinicId, appointment_id: appointmentId || null, patient_id: patient?.id ?? null, idempotency_key: key,
        consultation: chargeFee ? fee : null, consultation_discount: chargeFee ? off.fee || '0' : '0',
        items: items.map((s) => ({ service_id: s.id, quantity: qty[s.id], discount: off[s.id] || '0' })),
        discount_reason: discounted ? why : null,
      })
      navigate(`/billing/invoices/${made.id}`)
    } catch (x) { setErr((x as Error).message); setBusy(false) }
  }
  const discountInput = (id: string, label: string) => can('billing:admin') && (
    <input aria-label={`Discount on ${label}`} placeholder="Discount ₹" type="number" min="0" step="0.01" value={off[id] ?? ''} onChange={(e) => setOff({ ...off, [id]: e.target.value })} style={{ width: '8rem' }} />
  )

  return (
    <>
      {(err || options.error || visits.error) && <Alert kind="error">{err || options.error || visits.error}</Alert>}
      <h2>1. Who is it for?</h2>
      {a ? (
        <p><strong>{a.patient_name}</strong>, booking {a.reference} with {a.doctor_name} <Button variant="secondary" onClick={() => setAppointmentId('')}>Change</Button></p>
      ) : patient ? (
        <p><strong>{patient.name}</strong> ({patient.clinic_patient_number}), services only <Button variant="secondary" onClick={() => setPatient(null)}>Change</Button></p>
      ) : (
        <>
          <FormField id="ni-date" label="A visit on" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          <ul>
            {visits.data?.filter((v) => !['cancelled', 'no_show', 'requested'].includes(v.status)).map((v) => (
              <li key={v.id} style={{ marginBottom: '.4rem' }}><Button variant="secondary" onClick={() => setAppointmentId(v.id)}>{new Date(v.start_at).toLocaleTimeString([], { timeStyle: 'short', timeZone: v.timezone })} · {v.patient_name} · {v.doctor_name}</Button></li>
            ))}
          </ul>
          {visits.data?.length === 0 && <p>No visits on this day.</p>}
          <form onSubmit={search} style={{ display: 'flex', gap: '.5rem', alignItems: 'end', flexWrap: 'wrap' }}>
            <FormField id="ni-q" label="Or bill a patient without a visit" value={q} onChange={(e) => setQ(e.target.value)} minLength={3} required />
            <div style={{ marginBottom: '1rem' }}><Button type="submit" variant="secondary">Search</Button></div>
          </form>
          <ul>{hits.map((h) => <li key={h.id}><Button variant="secondary" onClick={() => setPatient(h)}>{h.name} ({h.clinic_patient_number})</Button></li>)}</ul>
        </>
      )}

      {(a || patient) && (
        <>
          <h2>2. What is charged?</h2>
          {a && (a.invoice_number ? <Alert kind="info">The consultation is already on invoice {a.invoice_number}.</Alert> : (
            <p>
              <label htmlFor="ni-fee">Consultation </label>
              <select id="ni-fee" value={fee} onChange={(e) => setFee(e.target.value)}>
                <option value="consultation">Consultation fee {money(a.consultation_fee)}</option>
                <option value="follow_up">Follow-up fee {money(a.follow_up_fee)}</option>
                <option value="">No consultation charge</option>
              </select>{' '}{fee !== '' && discountInput('fee', 'the consultation')}
            </p>
          ))}
          {options.data?.services.length === 0 && <p>The price list is empty.</p>}
          <ul>
            {options.data?.services.map((s) => (
              <li key={s.id} style={{ marginBottom: '.5rem' }}>
                <input aria-label={`Quantity of ${s.name}`} type="number" min="0" max="100" value={qty[s.id] ?? 0} onChange={(e) => setQty({ ...qty, [s.id]: Number(e.target.value) })} style={{ width: '4.5rem' }} />{' '}
                {s.name}, {money(s.price)}{Number(s.tax_rate) > 0 && ` + ${Number(s.tax_rate)}% tax`}{' '}
                {qty[s.id] > 0 && discountInput(s.id, s.name)}
              </li>
            ))}
          </ul>
          {discounted && <FormField id="ni-why" label="Reason for the discount" value={why} onChange={(e) => setWhy(e.target.value)} maxLength={300} />}
          <p>An issued invoice cannot be edited. Check it before issuing.</p>
          <Button disabled={busy || (!chargeFee && items.length === 0)} onClick={issue}>Issue invoice</Button>
        </>
      )}
    </>
  )
}
