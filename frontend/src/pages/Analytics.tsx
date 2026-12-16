import { useState, type FormEvent } from 'react'
import { AnalyticsReport } from '../components/AnalyticsReport'
import { useClinic } from '../components/ClinicSelect'
import { Alert, Button, FormField, Loading, Table } from '../components/ui'
import { put } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Doc { id: string; full_name: string }
interface Measure { key: string; label: string; directions: string[]; unit: string | null }
interface Limit { measure: string; direction: string; value: number; unit: string; active: boolean }

const TABS: [string, string][] = [['appointments', 'Appointments'], ['money', 'Money'], ['limits', 'Reading limits']]

/** A clinic admin's figures, and the limits that flag readings for doctors. */
export function Analytics() {
  const { clinicId, select, error } = useClinic()
  const [tab, setTab] = useState('appointments')
  const [doctorId, setDoctorId] = useState('')
  const doctors = useLoad<Doc[]>(`/doctors?clinic_id=${clinicId}`, !!clinicId)
  return (
    <>
      <h1>Analytics</h1>
      {(error || doctors.error) && <Alert kind="error">{error || doctors.error}</Alert>}
      <div className="no-print" style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', alignItems: 'end', marginBottom: '1rem' }}>
        {select}
        {tab !== 'limits' && (
          <div><label htmlFor="an-doctor">Doctor</label><br />
            <select id="an-doctor" value={doctorId} onChange={(e) => setDoctorId(e.target.value)}>
              <option value="">All doctors</option>
              {doctors.data?.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
            </select></div>
        )}
      </div>
      <p className="no-print" role="tablist">
        {TABS.map(([k, label]) => <span key={k} style={{ marginRight: '.5rem' }}><Button role="tab" aria-selected={tab === k} variant={tab === k ? undefined : 'secondary'} onClick={() => setTab(k)}>{label}</Button></span>)}
      </p>
      {clinicId && tab !== 'limits' && <AnalyticsReport key={`${tab}-${clinicId}`} path={`/analytics/${tab}`} params={{ clinic_id: clinicId, ...(doctorId && { doctor_id: doctorId }) }} csvName={tab} />}
      {clinicId && tab === 'limits' && <Limits key={clinicId} clinicId={clinicId} />}
    </>
  )
}

function Limits({ clinicId }: { clinicId: string }) {
  const load = useLoad<{ measures: Measure[]; limits: Limit[] }>(`/analytics/thresholds?clinic_id=${clinicId}`)
  const [measure, setMeasure] = useState('bp_systolic')
  const [direction, setDirection] = useState('above')
  const [value, setValue] = useState('')
  const [unit, setUnit] = useState('')
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const measures = load.data?.measures ?? []
  const m = measures.find((x) => x.key === measure)
  const chosen = m?.directions.includes(direction) ? direction : (m?.directions[0] ?? 'above')
  const label = (key: string) => measures.find((x) => x.key === key)?.label ?? key
  const save = async (body: Omit<Limit, 'active'> & { active: boolean }, ok: string) => {
    setErr(''); setMsg('')
    try { await put('/analytics/thresholds', { clinic_id: clinicId, ...body }); setMsg(ok); load.reload() } catch (x) { setErr((x as Error).message) }
  }
  const add = (e: FormEvent) => {
    e.preventDefault()
    save({ measure, direction: chosen, value: Number(value), unit: m?.unit ?? unit, active: true }, 'Limit saved.')
    setValue('')
  }
  if (load.error) return <Alert kind="error">{load.error}</Alert>
  if (!load.data) return <Loading />
  return (
    <>
      <p>A reading outside a limit is marked for your doctors to review. It is not a diagnosis, patients do not see it, and nothing is sent. No limits are preset.</p>
      {msg && <Alert kind="success">{msg}</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      <Table rows={load.data.limits} rowKey={(l) => `${l.measure}-${l.direction}`} empty="No limits set, so nothing is flagged" columns={[
        { header: 'Measure', cell: (l) => label(l.measure) },
        { header: 'Flag when', cell: (l) => `${l.direction} ${l.value} ${l.unit}` },
        { header: 'State', cell: (l) => (l.active ? 'On' : 'Off') },
        { header: 'Action', cell: (l) => <Button variant="secondary" onClick={() => save({ ...l, active: !l.active }, l.active ? 'Switched off.' : 'Switched on.')}>{l.active ? 'Switch off' : 'Switch on'}</Button> },
      ]} />
      <form onSubmit={add} aria-label="Set a limit" style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', alignItems: 'end', marginTop: '1rem' }}>
        <div style={{ marginBottom: '1rem' }}><label htmlFor="th-measure">Measure</label><br />
          <select id="th-measure" value={measure} onChange={(e) => setMeasure(e.target.value)}>{measures.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}</select></div>
        <div style={{ marginBottom: '1rem' }}><label htmlFor="th-direction">Flag when</label><br />
          <select id="th-direction" value={chosen} onChange={(e) => setDirection(e.target.value)}>{m?.directions.map((d) => <option key={d}>{d}</option>)}</select></div>
        <FormField id="th-value" label="Number" type="number" step="0.01" min="0.01" value={value} onChange={(e) => setValue(e.target.value)} required />
        {m?.unit ? <p>{m.unit}</p> : <FormField id="th-unit" label="Unit, as on your reports" value={unit} maxLength={30} onChange={(e) => setUnit(e.target.value)} required />}
        <div style={{ marginBottom: '1rem' }}><Button type="submit">Save limit</Button></div>
      </form>
    </>
  )
}
