import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useClinic } from '../components/ClinicSelect'
import { Alert, Button, FormField, Loading, Table } from '../components/ui'
import { patch, post, put } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Settings { allow_partial: boolean; tax_registration: string | null }
interface Service { id: string; name: string; price: string; tax_rate: string; active: boolean }

/** A clinic admin's price list and billing settings. */
export function BillingSetup() {
  const { clinicId, select, error } = useClinic()
  return (
    <>
      <p><Link to="/billing">Back to billing</Link></p>
      <h1>Price list and settings</h1>
      {error && <Alert kind="error">{error}</Alert>}
      {select}
      {clinicId && <ForClinic key={clinicId} clinicId={clinicId} />}
    </>
  )
}

function ForClinic({ clinicId }: { clinicId: string }) {
  const services = useLoad<Service[]>(`/billing/services?clinic_id=${clinicId}`)
  const settings = useLoad<Settings>(`/billing/settings?clinic_id=${clinicId}`)
  const [name, setName] = useState('')
  const [price, setPrice] = useState('')
  const [tax, setTax] = useState('0')
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setErr(''); setMsg('')
    try { await fn(); setMsg(ok); services.reload(); settings.reload() } catch (x) { setErr((x as Error).message) }
  }
  const add = (e: FormEvent) => {
    e.preventDefault()
    run(async () => { await post('/billing/services', { clinic_id: clinicId, name, price, tax_rate: tax }); setName(''); setPrice('') }, 'Service added.')
  }
  const save = (change: Partial<Settings>) => run(() => put('/billing/settings', { clinic_id: clinicId, ...settings.data, ...change }), 'Settings saved.')
  const reprice = (s: Service, value: string) => { if (value && Number(value) !== Number(s.price)) run(() => patch(`/billing/services/${s.id}`, { price: value }), 'Price changed. Issued invoices keep their price.') }

  return (
    <>
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || services.error || settings.error) && <Alert kind="error">{err || services.error || settings.error}</Alert>}
      <h2>Settings</h2>
      {settings.data && (
        <>
          <p><label><input type="checkbox" checked={settings.data.allow_partial} onChange={(e) => save({ allow_partial: e.target.checked })} /> Accept part payments</label></p>
          <FormField id="bs-tax" key={settings.data.tax_registration ?? ''} label="Tax registration number (printed on invoices)" defaultValue={settings.data.tax_registration ?? ''} maxLength={40} onBlur={(e) => { if (e.target.value !== (settings.data?.tax_registration ?? '')) save({ tax_registration: e.target.value || null }) }} />
        </>
      )}
      <h2>Services</h2>
      <p>Consultation fees come from each doctor's settings at this clinic.</p>
      {services.loading && !services.data ? <Loading /> : (
        <Table rows={services.data ?? []} rowKey={(s) => s.id} empty="No services yet" columns={[
          { header: 'Service', cell: (s) => <>{s.name}{!s.active && ' (not offered)'}</> },
          { header: 'Price ₹', cell: (s) => <input aria-label={`Price of ${s.name}`} type="number" min="0" step="0.01" key={s.price} defaultValue={s.price} onBlur={(e) => reprice(s, e.target.value)} style={{ width: '8rem' }} /> },
          { header: 'Tax', cell: (s) => `${Number(s.tax_rate)}%` },
          { header: 'Actions', cell: (s) => <Button variant="secondary" onClick={() => run(() => patch(`/billing/services/${s.id}`, { active: !s.active }), 'Updated.')}>{s.active ? 'Stop offering' : 'Offer again'}</Button> },
        ]} />
      )}
      <form onSubmit={add} style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', alignItems: 'end', marginTop: '1rem' }}>
        <FormField id="bs-name" label="New service" value={name} onChange={(e) => setName(e.target.value)} minLength={2} maxLength={200} required />
        <FormField id="bs-price" label="Price ₹" type="number" min="0" step="0.01" value={price} onChange={(e) => setPrice(e.target.value)} required />
        <FormField id="bs-rate" label="Tax %" type="number" min="0" max="100" step="0.01" value={tax} onChange={(e) => setTax(e.target.value)} required />
        <div style={{ marginBottom: '1rem' }}><Button type="submit">Add</Button></div>
      </form>
    </>
  )
}
