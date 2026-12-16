import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { HistorySummary, NoteDraft } from '../components/Ai'
import { Alert, Button, FormField, Loading } from '../components/ui'
import { ReasonDialog } from '../components/ReasonDialog'
import { ApiError, api, post, put } from '../lib/api'

interface Dx { id: string; diagnosis_id: string | null; code: string | null; label: string; is_primary: boolean; note: string | null }
interface Addendum { id: string; reason: string; text: string; author_name: string | null; created_at: string }
interface Consult {
  id: string; status: 'draft' | 'in_progress' | 'finalized'; version: number; patient_name: string; clinic_name: string; doctor_name: string
  appointment_reference: string; appointment_status: string; editable: boolean; can_add_addendum: boolean
  chief_complaint: string | null; symptoms: string | null; symptom_duration: string | null; history: string | null
  examination: string | null; assessment: string | null; plan: string | null; notes: string | null
  medications_reviewed_at: string | null; finalized_at: string | null; updated_at: string
  diagnoses: Dx[]; addenda: Addendum[]; revisions: { revision: number; kind: string; author_name: string | null; created_at: string }[]
}
interface Item { id: string; kind: 'allergy' | 'condition' | 'medication' | 'procedure' | 'vaccination'; name: string; detail: string | null; clinic_name: string; via_consent: boolean; recorded_by_name: string | null }
interface Vital { id: string; measured_at: string; source: string; clinic_name: string; via_consent: boolean; bp_systolic: number | null; bp_diastolic: number | null; pulse: number | null; temperature_c: number | null; height_cm: number | null; weight_kg: number | null; bmi: number | null; respiratory_rate: number | null; spo2: number | null }
interface Cat { id: string; code: string; name: string }
type Form = { chief_complaint: string; symptoms: string; symptom_duration: string; history: string; examination: string; assessment: string; plan: string; notes: string }
type DxLine = { diagnosis_id?: string; label: string; code?: string | null; is_primary: boolean }

const FIELDS: [keyof Form, string, boolean][] = [
  ['chief_complaint', 'Chief complaint', false], ['symptoms', 'Symptoms', true], ['symptom_duration', 'Symptom duration', false], ['history', 'Relevant history', true],
  ['examination', 'Clinical examination', true], ['assessment', 'Assessment', true], ['plan', 'Plan', true], ['notes', 'Clinical notes', true],
]
const toForm = (c: Consult): Form => Object.fromEntries(FIELDS.map(([k]) => [k, c[k] ?? ''])) as Form
const stamp = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
const vitalsText = (v: Vital) => [
  v.bp_systolic != null && `BP ${v.bp_systolic}/${v.bp_diastolic} mmHg`, v.pulse != null && `pulse ${v.pulse}/min`, v.temperature_c != null && `${v.temperature_c} °C`,
  v.spo2 != null && `SpO₂ ${v.spo2}%`, v.respiratory_rate != null && `resp ${v.respiratory_rate}/min`, v.height_cm != null && `${v.height_cm} cm`,
  v.weight_kg != null && `${v.weight_kg} kg`, v.bmi != null && `BMI ${v.bmi}`,
].filter(Boolean).join(', ')

/** The doctor's consultation workspace: document, record vitals and clinical items, finalise, then add addenda. */
export function Consultation() {
  const { id } = useParams()
  const nav = useNavigate()
  const [c, setC] = useState<Consult | null>(null)
  const [form, setForm] = useState<Form | null>(null)
  const [dx, setDx] = useState<DxLine[]>([])
  const [reviewed, setReviewed] = useState(false)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const [dirty, setDirty] = useState(false)
  const [loading, setLoading] = useState(true)

  const adopt = useCallback((x: Consult) => {
    setC(x); setForm(toForm(x)); setReviewed(!!x.medications_reviewed_at); setDirty(false)
    setDx(x.diagnoses.map((d) => ({ label: d.label, code: d.code, is_primary: d.is_primary, diagnosis_id: d.diagnosis_id ?? undefined })))
  }, [])
  useEffect(() => {
    post<Consult>(`/appointments/${id}/consultation`).then(adopt).catch((e: Error) => setErr(e.message)).finally(() => setLoading(false))
  }, [id, adopt])

  const fail = (x: unknown) => setErr(x instanceof ApiError && x.code === 'stale_version' ? 'This consultation was changed elsewhere. Reload the page to see the latest.' : (x as Error).message)
  const body = () => ({
    version: c?.version, ...form, medications_reviewed: reviewed,
    diagnoses: dx.map((d) => (d.diagnosis_id ? { diagnosis_id: d.diagnosis_id, is_primary: d.is_primary } : { label: d.label, is_primary: d.is_primary })),
  })
  const save = async (quiet = false) => {
    setErr(''); setMsg('')
    try { const x = await put<Consult>(`/appointments/${id}/consultation`, body()); adopt(x); if (!quiet) setMsg('Draft saved.'); return x } catch (e) { fail(e); return null }
  }
  const finalize = async (complete: boolean) => {
    const saved = await save(true)
    if (!saved) return
    try { adopt(await post<Consult>(`/appointments/${id}/consultation/finalize`, { version: saved.version, complete_appointment: complete })); setMsg(complete ? 'Consultation finalized and appointment completed.' : 'Consultation finalized.') } catch (e) { fail(e) }
  }

  if (loading) return <Loading />
  if (!c || !form) return <><p><Link to="/workspace">← My day</Link></p><Alert kind="error">{err || 'Consultation unavailable'}</Alert></>
  const ro = !c.editable
  const set = (k: keyof Form, v: string) => { setForm({ ...form, [k]: v }); setDirty(true) }
  return (
    <>
      <p><Link to="/workspace">← My day</Link> · <Link to={`/workspace/${id}`}>Patient chart</Link> · <Link to={`/workspace/${id}/prescription`}>Prescription</Link> · <Link to={`/workspace/${id}/labs`}>Tests and reports</Link> · <Link to={`/workspace/${id}/trends`}>Trends</Link></p>
      <h1>Consultation — {c.patient_name}</h1>
      <p>{c.appointment_reference} · {c.clinic_name} · {c.doctor_name} · status: <strong>{c.status.replace('_', ' ')}</strong>{c.finalized_at ? ` (${stamp(c.finalized_at)})` : ''}</p>
      {msg && <Alert kind="success">{msg}</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      {c.status === 'finalized' && <Alert kind="info">This record is finalized and cannot be edited. Corrections are added as addenda below; the original stays unchanged.</Alert>}
      <VitalsPanel id={id!} canRecord={['checked_in', 'waiting', 'in_consultation'].includes(c.appointment_status)} />
      <HistorySummary appointmentId={id!} />
      {!ro && <NoteDraft appointmentId={id!} version={c.version} dirty={dirty} labels={FIELDS.map(([k, label]) => [k, label])}
        onAdded={() => { api<Consult>(`/appointments/${id}/consultation`).then((x) => { adopt(x); setMsg('Draft added to the form.') }).catch(fail) }} />}
      <form onSubmit={(e) => e.preventDefault()} aria-label="Consultation notes">
        <h2>Consultation notes</h2>
        {FIELDS.map(([k, label, long]) => long
          ? <div key={k} style={{ marginBottom: '.75rem' }}><label htmlFor={`c-${k}`}>{label}</label><br /><textarea id={`c-${k}`} rows={3} style={{ width: '100%' }} readOnly={ro} value={form[k]} maxLength={5000} onChange={(e) => set(k, e.target.value)} /></div>
          : <FormField key={k} id={`c-${k}`} label={label} readOnly={ro} value={form[k]} onChange={(e) => set(k, e.target.value)} />)}
        <Diagnoses lines={dx} ro={ro} onChange={(l) => { setDx(l); setDirty(true) }} />
        <ItemsPanel id={id!} ro={c.status === 'finalized' && c.appointment_status === 'completed'} reviewed={reviewed} ro2={ro} onReviewed={(v) => { setReviewed(v); setDirty(true) }} />
        {!ro && (
          <p>
            <Button onClick={() => save()} disabled={!dirty}>Save draft</Button>{' '}
            <Button onClick={() => finalize(true)}>Finalize and complete appointment</Button>{' '}
            <Button variant="secondary" onClick={() => finalize(false)}>Finalize only</Button>{' '}
            {dirty && <small>Unsaved changes</small>}
          </p>
        )}
      </form>
      {c.status === 'finalized' && <Addenda id={id!} c={c} onAdded={adopt} onError={setErr} />}
      {c.status === 'finalized' && c.appointment_status === 'in_consultation' && <Button onClick={async () => { try { await post(`/appointments/${id}/status`, { status: 'completed' }); nav('/workspace') } catch (e) { fail(e) } }}>Complete appointment</Button>}
      <section aria-label="History"><h2>Record history</h2>
        <ol>{c.revisions.map((r) => <li key={r.revision}>{stamp(r.created_at)} — {r.kind} by {r.author_name ?? 'unknown'}</li>)}</ol></section>
    </>
  )
}

function Diagnoses({ lines, ro, onChange }: { lines: DxLine[]; ro: boolean; onChange: (l: DxLine[]) => void }) {
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<Cat[]>([])
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return }
    const t = setTimeout(() => { api<Cat[]>(`/diagnoses?q=${encodeURIComponent(q.trim())}`).then(setHits).catch(() => setHits([])) }, 250)
    return () => clearTimeout(t)
  }, [q])
  const add = (l: DxLine) => { if (!lines.some((x) => (x.code ?? x.label).toLowerCase() === (l.code ?? l.label).toLowerCase())) onChange([...lines, { ...l, is_primary: lines.length === 0 }]); setQ(''); setHits([]) }
  return (
    <section aria-label="Diagnoses"><h2>Diagnoses</h2>
      <ul>{lines.map((d, i) => (
        <li key={`${d.code ?? d.label}-${i}`}>
          {d.code ? `${d.code} — ` : ''}{d.label}{' '}
          {ro ? (d.is_primary && <strong>(primary)</strong>) : (
            <>
              <label><input type="radio" name="primary-dx" checked={d.is_primary} onChange={() => onChange(lines.map((x, j) => ({ ...x, is_primary: j === i })))} /> primary</label>{' '}
              <Button variant="secondary" onClick={() => onChange(lines.filter((_, j) => j !== i))}>Remove</Button>
            </>
          )}
        </li>))}</ul>
      {lines.length === 0 && <p>No diagnosis added yet.</p>}
      {!ro && (
        <>
          <FormField id="dx-search" label="Search diagnosis (name or ICD-10 code)" value={q} onChange={(e) => setQ(e.target.value)} />
          <ul aria-label="Search results">{hits.map((h) => <li key={h.id}><Button variant="secondary" onClick={() => add({ diagnosis_id: h.id, code: h.code, label: h.name, is_primary: false })}>{h.code} — {h.name}</Button></li>)}</ul>
          {q.trim().length >= 2 && <Button variant="secondary" onClick={() => add({ label: q.trim(), is_primary: false })}>Add “{q.trim()}” as free text</Button>}
          <p><small>The list is a search aid, not a recommendation. Use free text for anything it does not cover.</small></p>
        </>
      )}
    </section>
  )
}

function VitalsPanel({ id, canRecord }: { id: string; canRecord: boolean }) {
  const [rows, setRows] = useState<Vital[]>([])
  const [f, setF] = useState({ sys: '', dia: '', pulse: '', temp: '', tu: 'C', h: '', hu: 'cm', w: '', wu: 'kg', rr: '', spo2: '' })
  const [err, setErr] = useState('')
  const load = useCallback(() => { api<Vital[]>(`/appointments/${id}/vitals`).then(setRows).catch(() => setRows([])) }, [id])
  useEffect(load, [load])
  const num = (s: string) => (s.trim() === '' ? undefined : Number(s))
  const bmi = (() => { const h = num(f.h), w = num(f.w); if (!h || !w) return null; const cm = f.hu === 'cm' ? h : h * 2.54; const kg = f.wu === 'kg' ? w : w * 0.45359237; return (kg / (cm / 100) ** 2).toFixed(1) })()
  const submit = async () => {
    setErr('')
    try {
      await post(`/appointments/${id}/vitals`, { bp_systolic: num(f.sys), bp_diastolic: num(f.dia), pulse: num(f.pulse), temperature: num(f.temp), temperature_unit: f.tu, height: num(f.h), height_unit: f.hu, weight: num(f.w), weight_unit: f.wu, respiratory_rate: num(f.rr), spo2: num(f.spo2) })
      setF({ ...f, sys: '', dia: '', pulse: '', temp: '', h: '', w: '', rr: '', spo2: '' }); load()
    } catch (e) { setErr((e as Error).message) }
  }
  const inp = (k: keyof typeof f, label: string) => <FormField id={`v-${k}`} label={label} type="number" step="any" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} style={{ width: 110 }} />
  const unit = (k: 'tu' | 'hu' | 'wu', opts: string[], label: string) => <div><label htmlFor={`v-${k}`}>{label}</label><br /><select id={`v-${k}`} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })}>{opts.map((o) => <option key={o}>{o}</option>)}</select></div>
  return (
    <section aria-label="Vitals"><h2>Vitals</h2>
      {err && <Alert kind="error">{err}</Alert>}
      {canRecord && (
        <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap', alignItems: 'end' }}>
          {inp('sys', 'Systolic (mmHg)')}{inp('dia', 'Diastolic (mmHg)')}{inp('pulse', 'Pulse (/min)')}
          {inp('temp', 'Temperature')}{unit('tu', ['C', 'F'], '°')}
          {inp('h', 'Height')}{unit('hu', ['cm', 'in'], 'Unit')}
          {inp('w', 'Weight')}{unit('wu', ['kg', 'lb'], 'Unit')}
          {inp('rr', 'Resp. rate (/min)')}{inp('spo2', 'SpO₂ (%)')}
          <div style={{ marginBottom: '1rem' }}><Button variant="secondary" onClick={submit}>Record vitals</Button></div>
        </div>
      )}
      {bmi && <p>BMI (calculated): {bmi} kg/m²</p>}
      <ul>{rows.map((v) => <li key={v.id}>{stamp(v.measured_at)} — {vitalsText(v)} <small>({v.source}, {v.clinic_name}{v.via_consent ? ', shared with consent' : ''})</small></li>)}</ul>
      {rows.length === 0 && <p>No vitals recorded.</p>}
    </section>
  )
}

function ItemsPanel({ id, ro, reviewed, ro2, onReviewed }: { id: string; ro: boolean; reviewed: boolean; ro2: boolean; onReviewed: (v: boolean) => void }) {
  const [items, setItems] = useState<Item[]>([])
  const [kind, setKind] = useState<Item['kind']>('allergy')
  const [name, setName] = useState('')
  const [detail, setDetail] = useState('')
  const [err, setErr] = useState('')
  const load = useCallback(() => { api<Item[]>(`/appointments/${id}/clinical-items`).then(setItems).catch(() => setItems([])) }, [id])
  useEffect(load, [load])
  const add = async () => { setErr(''); try { await post(`/appointments/${id}/clinical-items`, { kind, name, detail: detail || null }); setName(''); setDetail(''); load() } catch (e) { setErr((e as Error).message) } }
  const [closing, setClosing] = useState<Item | null>(null)
  const close = async (i: Item, resolution: string) => {
    try { await post(`/appointments/${id}/clinical-items/${i.id}/resolve`, { status: 'resolved', resolution }); setClosing(null); load() } catch (e) { setErr((e as Error).message); setClosing(null) }
  }
  const groups: [Item['kind'], string][] = [['allergy', 'Allergies and adverse reactions'], ['condition', 'Existing conditions'], ['medication', 'Current medications'], ['procedure', 'Surgeries and procedures'], ['vaccination', 'Vaccinations']]
  return (
    <section aria-label="Allergies, conditions and medications"><h2>Allergies, conditions and medications</h2>
      {err && <Alert kind="error">{err}</Alert>}
      {groups.map(([k, title]) => (
        <div key={k}><h3>{title}</h3>
          <ul>{items.filter((i) => i.kind === k).map((i) => <li key={i.id}>{i.name}{i.detail ? ` — ${i.detail}` : ''} <small>({i.clinic_name}{i.via_consent ? ', shared with consent' : ''})</small> {!ro && !i.via_consent && <Button variant="secondary" onClick={() => setClosing(i)}>Close entry</Button>}</li>)}</ul>
          {items.filter((i) => i.kind === k).length === 0 && <p>None recorded.</p>}
        </div>))}
      {!ro && (
        <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap', alignItems: 'end' }}>
          <div><label htmlFor="ci-kind">Type</label><br /><select id="ci-kind" value={kind} onChange={(e) => setKind(e.target.value as Item['kind'])}><option value="allergy">Allergy</option><option value="condition">Condition</option><option value="medication">Medication</option><option value="procedure">Surgery or procedure</option><option value="vaccination">Vaccination</option></select></div>
          <FormField id="ci-name" label="Name" value={name} onChange={(e) => setName(e.target.value)} />
          <FormField id="ci-detail" label="Reaction, dose or detail" value={detail} onChange={(e) => setDetail(e.target.value)} />
          <div style={{ marginBottom: '1rem' }}><Button variant="secondary" disabled={name.trim().length < 2} onClick={add}>Add</Button></div>
        </div>
      )}
      {closing && <ReasonDialog title={`Close: ${closing.name}`} onClose={() => setClosing(null)} onSubmit={(reason) => close(closing, reason)} />}
      <label><input type="checkbox" checked={reviewed} disabled={ro2} onChange={(e) => onReviewed(e.target.checked)} /> Current medications reviewed in this consultation</label>
    </section>
  )
}

function Addenda({ id, c, onAdded, onError }: { id: string; c: Consult; onAdded: (c: Consult) => void; onError: (m: string) => void }) {
  const [reason, setReason] = useState('')
  const [text, setText] = useState('')
  const submit = async () => { try { onAdded(await post<Consult>(`/appointments/${id}/consultation/addenda`, { reason, text })); setReason(''); setText('') } catch (e) { onError((e as Error).message) } }
  return (
    <section aria-label="Addenda"><h2>Addenda</h2>
      <ul>{c.addenda.map((a) => <li key={a.id}><strong>{stamp(a.created_at)} — {a.author_name}</strong> ({a.reason}): {a.text}</li>)}</ul>
      {c.addenda.length === 0 && <p>No addenda.</p>}
      <FormField id="ad-reason" label="Reason for addendum" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} />
      <div><label htmlFor="ad-text">Addendum</label><br /><textarea id="ad-text" rows={3} style={{ width: '100%' }} value={text} onChange={(e) => setText(e.target.value)} /></div>
      <Button variant="secondary" disabled={reason.trim().length < 3 || text.trim().length < 3} onClick={submit}>Add addendum</Button>
    </section>
  )
}
