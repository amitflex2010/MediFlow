import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Alert, Button, FormField, Loading } from '../components/ui'
import { ReasonDialog } from '../components/ReasonDialog'
import { ApiError, api, download, post, put } from '../lib/api'

interface Item {
  medicine_id: string | null; name: string; strength: string | null; dosage_form: string | null; route: string | null
  dose: string; frequency: string; duration_days: number | null; food: string | null; instructions: string | null
}
interface Rx {
  id: string; reference: string; display_reference: string; revision: number; status: string; version: number
  patient_name: string; clinic_name: string; doctor_name: string; items: Item[]; advice: string | null
  follow_up_note: string | null; follow_up_date: string | null; issued_at: string | null; amendment_reason: string | null
  warnings: { kind: string; message: string }[]; actions: string[]; content_hash: string | null
  history: { kind: string; revision: number; actor_name: string | null; created_at: string }[]
}
interface Med { id: string; display: string; generic_name: string; strength: string | null; dosage_form: string | null; route: string | null }
interface Line extends Item { key: string }

const FOOD: [string, string][] = [['', 'No instruction'], ['before_food', 'Before food'], ['after_food', 'After food'], ['with_food', 'With food'], ['empty_stomach', 'Empty stomach'], ['any', 'Any time']]
const stamp = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
let counter = 0
const blank = (): Line => ({ key: `n${counter++}`, medicine_id: null, name: '', strength: null, dosage_form: null, route: null, dose: '', frequency: '', duration_days: null, food: 'after_food', instructions: null })

/** Prescription editor: draft, review, issue, amend. Issued prescriptions are read-only. */
export function Prescription() {
  const { id } = useParams() // appointment id
  const [rx, setRx] = useState<Rx | null>(null)
  const [lines, setLines] = useState<Line[]>([])
  const [advice, setAdvice] = useState('')
  const [fuNote, setFuNote] = useState('')
  const [fuDate, setFuDate] = useState('')
  const [dirty, setDirty] = useState(false)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const [loading, setLoading] = useState(true)
  const [ask, setAsk] = useState<'amend' | null>(null)
  const [warn, setWarn] = useState<{ kind: string; message: string }[] | null>(null)

  const adopt = useCallback((x: Rx) => {
    setRx(x); setLines(x.items.map((i) => ({ ...i, key: `s${counter++}` }))); setAdvice(x.advice ?? ''); setFuNote(x.follow_up_note ?? ''); setFuDate(x.follow_up_date ?? ''); setDirty(false); setWarn(null)
  }, [])
  useEffect(() => {
    api<Rx>(`/appointments/${id}/prescription`).catch((e: ApiError) => (e.status === 404 ? post<Rx>(`/appointments/${id}/prescription`) : Promise.reject(e)))
      .then(adopt).catch((e: Error) => setErr(e.message)).finally(() => setLoading(false))
  }, [id, adopt])

  const fail = (e: unknown) => setErr(e instanceof ApiError && e.code === 'stale_version' ? 'This prescription changed elsewhere. Reload the page.' : (e as Error).message)
  const body = () => ({
    version: rx?.version, advice, follow_up_note: fuNote, follow_up_date: fuDate || null,
    items: lines.map((l) => ({ medicine_id: l.medicine_id ?? undefined, name: l.medicine_id ? undefined : l.name, strength: l.strength, dosage_form: l.dosage_form, route: l.route, dose: l.dose, frequency: l.frequency, duration_days: l.duration_days, food: l.food || null, instructions: l.instructions || null })),
  })
  const save = async (quiet = false) => {
    setErr(''); setMsg('')
    try { const x = await put<Rx>(`/prescriptions/${rx?.id}`, body()); adopt(x); if (!quiet) setMsg('Draft saved.'); return x } catch (e) { fail(e); return null }
  }
  const review = async () => {
    const saved = dirty ? await save(true) : rx
    if (!saved) return
    try { adopt(await post<Rx>(`/prescriptions/${saved.id}/review`)); setMsg('Reviewed. Check it once more, then issue.') } catch (e) { fail(e) }
  }
  const issue = async (ack = false) => {
    setErr(''); setMsg('')
    try { adopt(await post<Rx>(`/prescriptions/${rx?.id}/issue`, { version: rx?.version, acknowledge_warnings: ack })); setMsg('Prescription issued.') }
    catch (e) {
      if (e instanceof ApiError && e.code === 'warnings_unacknowledged') setWarn((e.details as { warnings: { kind: string; message: string }[] }).warnings)
      else fail(e)
    }
  }
  const run = async (fn: () => Promise<Rx>, ok: string) => { setErr(''); setMsg(''); try { adopt(await fn()); setMsg(ok) } catch (e) { fail(e) } }

  if (loading) return <Loading />
  if (!rx) return <><p><Link to={`/workspace/${id}/consult`}>← Consultation</Link></p><Alert kind="error">{err || 'Prescription unavailable'}</Alert></>
  const editable = rx.status === 'draft' || rx.status === 'reviewed'
  const upd = (i: number, patch: Partial<Line>) => { setLines(lines.map((l, j) => (j === i ? { ...l, ...patch } : l))); setDirty(true) }
  return (
    <>
      <p><Link to={`/workspace/${id}/consult`}>← Consultation</Link> · <Link to={`/workspace/${id}`}>Patient chart</Link></p>
      <h1>Prescription {rx.display_reference}</h1>
      <p>{rx.patient_name} · {rx.clinic_name} · {rx.doctor_name} · status: <strong>{rx.status}</strong>{rx.issued_at ? ` (issued ${stamp(rx.issued_at)})` : ''}</p>
      {rx.amendment_reason && <Alert kind="info">Amendment of the previous revision: {rx.amendment_reason}</Alert>}
      {msg && <Alert kind="success">{msg}</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      {editable && rx.warnings.length > 0 && <Alert kind="error">Check before issuing: {rx.warnings.map((w) => w.message).join(' · ')}</Alert>}
      {warn && (
        <Alert kind="error">
          Warnings: {warn.map((w) => w.message).join(' · ')}{' '}
          <Button onClick={() => issue(true)}>I have checked these, issue anyway</Button>
        </Alert>
      )}
      <h2>Medicines</h2>
      {lines.length === 0 && <p>No medicines added.</p>}
      {lines.map((l, i) => (
        <fieldset key={l.key} style={{ marginBottom: '.75rem' }} disabled={!editable}>
          <legend>{i + 1}. {l.name || 'New medicine'}</legend>
          {!l.medicine_id && <FormField id={`m-name-${i}`} label="Medicine name" value={l.name} onChange={(e) => upd(i, { name: e.target.value })} />}
          <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap' }}>
            <FormField id={`m-dose-${i}`} label="Dose" value={l.dose} onChange={(e) => upd(i, { dose: e.target.value })} />
            <FormField id={`m-freq-${i}`} label="Frequency" value={l.frequency} onChange={(e) => upd(i, { frequency: e.target.value })} />
            <FormField id={`m-days-${i}`} label="Days" type="number" min={1} max={730} value={l.duration_days ?? ''} onChange={(e) => upd(i, { duration_days: e.target.value ? Number(e.target.value) : null })} style={{ width: 90 }} />
            <div><label htmlFor={`m-food-${i}`}>Food</label><br /><select id={`m-food-${i}`} value={l.food ?? ''} onChange={(e) => upd(i, { food: e.target.value || null })}>{FOOD.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></div>
            <FormField id={`m-ins-${i}`} label="Additional instructions" value={l.instructions ?? ''} onChange={(e) => upd(i, { instructions: e.target.value })} />
          </div>
          {editable && <Button variant="secondary" onClick={() => { setLines(lines.filter((_, j) => j !== i)); setDirty(true) }}>Remove</Button>}
        </fieldset>
      ))}
      {editable && <MedicinePicker onPick={(m) => { setLines([...lines, { ...blank(), medicine_id: m?.id ?? null, name: m?.display ?? '', strength: m?.strength ?? null, dosage_form: m?.dosage_form ?? null, route: m?.route ?? null }]); setDirty(true) }} />}
      <div style={{ margin: '1rem 0' }}>
        <label htmlFor="rx-advice">Advice (non-medication)</label><br />
        <textarea id="rx-advice" rows={3} style={{ width: '100%' }} readOnly={!editable} value={advice} maxLength={3000} onChange={(e) => { setAdvice(e.target.value); setDirty(true) }} />
        <FormField id="rx-fu" label="Follow-up recommendation" readOnly={!editable} value={fuNote} onChange={(e) => { setFuNote(e.target.value); setDirty(true) }} />
        <FormField id="rx-fud" label="Follow-up on or after" type="date" readOnly={!editable} value={fuDate} onChange={(e) => { setFuDate(e.target.value); setDirty(true) }} />
      </div>
      <p>
        {editable && <><Button variant="secondary" onClick={() => save()} disabled={!dirty}>Save draft</Button>{' '}</>}
        {rx.status === 'draft' && <><Button onClick={review}>Review</Button>{' '}</>}
        {rx.status === 'reviewed' && <><Button onClick={() => issue(false)}>Issue prescription</Button>{' '}</>}
        {editable && <Button variant="secondary" onClick={() => run(() => post<Rx>(`/prescriptions/${rx.id}/discard`), 'Draft discarded.')}>Discard draft</Button>}
        {rx.actions.includes('download') && <><Button variant="secondary" onClick={() => download(`/prescriptions/${rx.id}/pdf`, `${rx.reference}.pdf`).catch(fail)}>Download PDF</Button>{' '}</>}
        {rx.actions.includes('amend') && <Button variant="secondary" onClick={() => setAsk('amend')}>Amend</Button>}
        {dirty && <small> Unsaved changes</small>}
      </p>
      {rx.content_hash && <p><small>Integrity code {rx.content_hash.slice(0, 16)}. The issued content is stored exactly as shown and cannot be changed; amendments create a new revision.</small></p>}
      <section aria-label="History"><h2>History</h2><ol>{rx.history.map((h, i) => <li key={i}>{stamp(h.created_at)} — revision {h.revision} {h.kind} by {h.actor_name ?? 'system'}</li>)}</ol></section>
      {ask && <ReasonDialog title="Amend prescription: why?" onClose={() => setAsk(null)} onSubmit={(reason) => { setAsk(null); run(() => post<Rx>(`/prescriptions/${rx.id}/amend`, { reason }), 'Amendment drafted. Review and issue it to replace the previous revision.') }} />}
    </>
  )
}

function MedicinePicker({ onPick }: { onPick: (m: Med | null) => void }) {
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<Med[]>([])
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return }
    const t = setTimeout(() => { api<Med[]>(`/medicines?q=${encodeURIComponent(q.trim())}`).then(setHits).catch(() => setHits([])) }, 250)
    return () => clearTimeout(t)
  }, [q])
  return (
    <section aria-label="Add medicine">
      <FormField id="med-search" label="Search medicine (generic or brand)" value={q} onChange={(e) => setQ(e.target.value)} />
      <ul aria-label="Medicine results">{hits.map((m) => <li key={m.id}><Button variant="secondary" onClick={() => { onPick(m); setQ(''); setHits([]) }}>{m.display}</Button></li>)}</ul>
      <Button variant="secondary" onClick={() => { onPick(null); setQ('') }}>Add a medicine not in the list</Button>
      <p><small>The catalogue is a search aid. Being listed is not a recommendation to prescribe.</small></p>
    </section>
  )
}
