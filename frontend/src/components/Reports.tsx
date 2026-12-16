import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { api, download, fetchBlob, patch, post, upload } from '../lib/api'
import { ReportExtraction } from './Ai'
import { ReasonDialog } from './ReasonDialog'
import { Alert, Button, FormField, Modal, Table } from './ui'

export interface Result { id: string; name: string; value: string; unit: string | null; ref_low: number | null; ref_high: number | null; ref_text: string | null; flag: 'normal' | 'low' | 'high' | 'abnormal' | null; flag_source: 'lab' | 'rule' | null; voided: boolean; void_reason: string | null }
export interface Review { note: string; doctor_name: string | null; follow_up_consultation_id: string | null; created_at: string }
export interface Report {
  id: string; title: string; report_date: string; source: 'clinic' | 'external_lab' | 'patient'; lab_name: string | null; clinic_name: string
  patient_name: string; order_reference: string | null; filename: string; content_type: string; uploaded_by_name: string | null
  category: string | null; description: string | null
  reviewed: boolean; entered_in_error: boolean; error_reason: string | null; via_consent: boolean; results: Result[]; reviews: Review[]
}
export interface CatalogueTest { id: string; name: string; category: string; kind: 'lab' | 'diagnostic'; description: string | null; sample_type: string | null; active: boolean; scope: 'platform' | 'clinic'; parameters: { id: string; name: string; unit: string | null; ref_low: number | null; ref_high: number | null; ref_text: string | null }[] }

const SOURCE = { clinic: 'Clinic', external_lab: 'External lab', patient: 'Uploaded by patient' }
const stamp = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
const today = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10) }
const range = (r: Result) => r.ref_text ?? (r.ref_low != null && r.ref_high != null ? `${r.ref_low} – ${r.ref_high}` : r.ref_low != null ? `≥ ${r.ref_low}` : r.ref_high != null ? `≤ ${r.ref_high}` : '—')

export function Select({ id, label, value, onChange, children }: { id: string; label: string; value: string; onChange: (v: string) => void; children: ReactNode }) {
  return (
    <div style={{ marginBottom: '1rem' }}>
      <label htmlFor={id}><strong>{label}</strong></label><br />
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>{children}</select>
    </div>
  )
}

export const CATEGORIES: [string, string][] = [
  ['lab_report', 'Lab report'], ['imaging', 'Scan or X-ray'], ['prescription', 'Prescription'], ['discharge_summary', 'Discharge summary'],
  ['surgery', 'Surgery'], ['vaccination', 'Vaccination'], ['other', 'Other'],
]
const categoryLabel = (key: string) => CATEGORIES.find(([k]) => k === key)?.[1] ?? key

/** Report file upload. `choices` adds the extra fields the caller needs (source, clinic or order). */
export function ReportUpload({ path, idPrefix, choices, extra, onDone }: { path: string; idPrefix: string; choices?: ReactNode; extra: Record<string, string>; onDone: () => void }) {
  const [title, setTitle] = useState('')
  const [date, setDate] = useState(today())
  const [lab, setLab] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [fileKey, setFileKey] = useState(0)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!file) return
    setErr(''); setBusy(true)
    const form = new FormData()
    form.append('file', file)
    form.append('title', title)
    form.append('report_date', date)
    if (lab.trim()) form.append('lab_name', lab.trim())
    Object.entries(extra).forEach(([k, v]) => v && form.append(k, v))
    try {
      await upload(path, form)
      setTitle(''); setLab(''); setFile(null); setFileKey((k) => k + 1); onDone()
    } catch (x) { setErr((x as Error).message) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={submit} aria-label="Upload report">
      {err && <Alert kind="error">{err}</Alert>}
      <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap', alignItems: 'end' }}>
        <FormField id={`${idPrefix}-title`} label="Report title" required minLength={2} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
        <FormField id={`${idPrefix}-date`} label="Report date" type="date" required max={today()} value={date} onChange={(e) => setDate(e.target.value)} />
        <FormField id={`${idPrefix}-lab`} label="Lab or provider (optional)" maxLength={200} value={lab} onChange={(e) => setLab(e.target.value)} />
        {choices}
        <FormField key={fileKey} id={`${idPrefix}-file`} label="File (PDF, JPEG or PNG, up to 5 MB)" type="file" required accept="application/pdf,image/jpeg,image/png" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <div style={{ marginBottom: '1rem' }}><Button type="submit" disabled={busy || !file}>{busy ? 'Uploading…' : 'Upload'}</Button></div>
      </div>
    </form>
  )
}

/** Preview and download. Files need the bearer token, so they are fetched and shown from memory. */
function FileButtons({ path, report }: { path: string; report: Report }) {
  const [url, setUrl] = useState('')
  const [err, setErr] = useState('')
  useEffect(() => () => { if (url) URL.revokeObjectURL(url) }, [url])
  const preview = async () => { setErr(''); try { setUrl(URL.createObjectURL(await fetchBlob(path))) } catch (e) { setErr((e as Error).message) } }
  const save = () => { setErr(''); download(`${path}?download=true`, report.filename).catch((e: Error) => setErr(e.message)) }
  return (
    <>
      {err && <Alert kind="error">{err}</Alert>}
      <p><Button variant="secondary" onClick={preview}>Preview</Button>{' '}<Button variant="secondary" onClick={save}>Download original</Button> <small>{report.filename}</small></p>
      <Modal title={report.title} open={!!url} onClose={() => setUrl('')}>
        {report.content_type === 'application/pdf'
          ? <iframe src={url} title={report.title} style={{ width: '100%', height: '60vh', border: 0 }} />
          : <img src={url} alt={report.title} style={{ maxWidth: '100%', maxHeight: '60vh' }} />}
      </Modal>
    </>
  )
}

/** One report with its values. Doctors also get result entry, review notes and corrections. */
export function ReportCard({ report: r, doctor, followUp, onChange }: { report: Report; doctor?: boolean; followUp?: string; onChange: () => void }) {
  const [err, setErr] = useState('')
  const [voiding, setVoiding] = useState<Result | null>(null)
  const [marking, setMarking] = useState(false)
  const run = async (fn: () => Promise<unknown>) => { setErr(''); try { await fn(); onChange(); return true } catch (e) { setErr((e as Error).message); return false } }
  return (
    <article aria-label={`Report ${r.title}`} style={{ border: '1px solid #ccc', borderRadius: 6, padding: '0 1rem', marginBottom: '1rem' }}>
      <h3>{r.title} <small>({r.report_date})</small></h3>
      <p>
        {SOURCE[r.source]}{r.lab_name ? ` · ${r.lab_name}` : ''} · {r.clinic_name}{r.order_reference ? ` · order ${r.order_reference}` : ''}{r.uploaded_by_name ? ` · uploaded by ${r.uploaded_by_name}` : ''}
        {r.category ? ` · ${categoryLabel(r.category)}` : ''}{r.via_consent && <strong> · shared with consent</strong>} · <strong>{r.reviewed ? 'Reviewed by doctor' : 'Not yet reviewed'}</strong>
      </p>
      {r.entered_in_error && <Alert kind="error">Entered in error: {r.error_reason}. The file is kept but hidden from the patient and the chart.</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      {r.description && <p>{r.description}</p>}
      {!doctor && r.source === 'patient' && <DocumentTools report={r} onChange={onChange} />}
      <FileButtons path={doctor ? `/reports/${r.id}/file` : `/me/reports/${r.id}/file`} report={r} />
      {r.results.length > 0 && (
        <Table rows={r.results} rowKey={(x) => x.id} columns={[
          { header: 'Test', cell: (x) => (x.voided ? <s>{x.name}</s> : x.name) },
          { header: 'Result', cell: (x) => (x.voided ? <><s>{x.value}</s> <small>voided: {x.void_reason}</small></> : `${x.value}${x.unit ? ` ${x.unit}` : ''}`) },
          { header: 'Reference range', cell: (x) => range(x) },
          { header: 'Flag', cell: (x) => (x.voided || !x.flag ? '—' : <>{x.flag === 'normal' ? 'Normal' : <strong>{x.flag.toUpperCase()}</strong>} <small>({x.flag_source === 'lab' ? 'as reported' : 'from range'})</small></>) },
          ...(doctor ? [{ header: 'Actions', cell: (x: Result) => (x.voided ? null : <Button variant="secondary" onClick={() => setVoiding(x)}>Void</Button>) }] : []),
        ]} />
      )}
      {doctor && r.reviews.map((v, i) => <p key={i}><strong>Review by {v.doctor_name}</strong> ({stamp(v.created_at)}{v.follow_up_consultation_id ? ', linked to a follow-up consultation' : ''}): {v.note}</p>)}
      {doctor && !r.entered_in_error && (
        <>
          <ReportExtraction reportId={r.id} onRecorded={onChange} />
          <ResultEntry reportId={r.id} onSave={(results) => run(() => post(`/reports/${r.id}/results`, { results }))} />
          <ReviewForm reportId={r.id} followUp={followUp} onSave={(body) => run(() => post(`/reports/${r.id}/reviews`, body))} />
          {!r.via_consent && <p><Button variant="secondary" onClick={() => setMarking(true)}>Mark as entered in error</Button></p>}
        </>
      )}
      {voiding && <ReasonDialog title={`Void result: ${voiding.name}`} onClose={() => setVoiding(null)} onSubmit={(reason) => { const id = voiding.id; setVoiding(null); run(() => post(`/results/${id}/void`, { reason })) }} />}
      {marking && <ReasonDialog title="Mark report as entered in error" onClose={() => setMarking(false)} onSubmit={(reason) => { setMarking(false); run(() => post(`/reports/${r.id}/entered-in-error`, { reason })) }} />}
    </article>
  )
}

interface Line { parameter_id?: string; name: string; value: string; unit: string; ref_low: string; ref_high: string; flag: string }
const BLANK: Line = { name: '', value: '', unit: '', ref_low: '', ref_high: '', flag: '' }

function ResultEntry({ reportId, onSave }: { reportId: string; onSave: (results: unknown[]) => Promise<boolean> }) {
  const [open, setOpen] = useState(false)
  const [lines, setLines] = useState<Line[]>([BLANK])
  const [tests, setTests] = useState<CatalogueTest[]>([])
  useEffect(() => { if (open) api<CatalogueTest[]>('/lab-tests').then(setTests).catch(() => setTests([])) }, [open])
  if (!open) return <p><Button variant="secondary" onClick={() => setOpen(true)}>Enter result values</Button></p>
  const set = (i: number, k: keyof Line, v: string) => setLines(lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)))
  const prefill = (testId: string) => {
    const t = tests.find((x) => x.id === testId)
    if (t) setLines([...lines.filter((l) => l.name || l.value), ...t.parameters.map((p) => ({ ...BLANK, parameter_id: p.id, name: p.name, unit: p.unit ?? '', ref_low: p.ref_low?.toString() ?? '', ref_high: p.ref_high?.toString() ?? '' }))])
  }
  const num = (s: string) => (s.trim() === '' ? undefined : Number(s))
  const filled = lines.filter((l) => l.value.trim() && l.name.trim())
  const save = async () => {
    const ok = await onSave(filled.map((l) => ({ parameter_id: l.parameter_id, name: l.name.trim(), value: l.value.trim(), unit: l.unit.trim() || undefined, ref_low: num(l.ref_low), ref_high: num(l.ref_high), flag: l.flag || undefined })))
    if (ok) { setLines([BLANK]); setOpen(false) }
  }
  const box = (i: number, k: keyof Line, label: string, width: number, type = 'text') => <FormField id={`r-${reportId}-${i}-${k}`} label={label} type={type} step="any" value={lines[i][k] ?? ''} onChange={(e) => set(i, k, e.target.value)} style={{ width }} />
  return (
    <section aria-label="Enter results">
      <p><small>Copy the values as printed on the report, with the lab's own reference range. The original file stays attached.</small></p>
      <Select id={`r-${reportId}-test`} label="Start from a catalogue test" value="" onChange={prefill}>
        <option value="">Choose…</option>
        {tests.filter((t) => t.parameters.length).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
      </Select>
      {lines.map((_, i) => (
        <div key={i} style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap', alignItems: 'end' }}>
          {box(i, 'name', 'Test', 180)}{box(i, 'value', 'Value', 90)}{box(i, 'unit', 'Unit', 90)}{box(i, 'ref_low', 'Range low', 90, 'number')}{box(i, 'ref_high', 'Range high', 90, 'number')}
          <Select id={`r-${reportId}-${i}-flag`} label="Flag on report" value={lines[i].flag} onChange={(v) => set(i, 'flag', v)}>
            <option value="">Work out from range</option><option value="normal">Normal</option><option value="low">Low</option><option value="high">High</option><option value="abnormal">Abnormal</option>
          </Select>
        </div>
      ))}
      <p>
        <Button variant="secondary" onClick={() => setLines([...lines, BLANK])}>Add row</Button>{' '}
        <Button disabled={!filled.length} onClick={save}>Save results</Button>{' '}
        <Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
      </p>
    </section>
  )
}

function ReviewForm({ reportId, followUp, onSave }: { reportId: string; followUp?: string; onSave: (body: unknown) => Promise<boolean> }) {
  const [note, setNote] = useState('')
  const [link, setLink] = useState(false)
  const save = async () => { if (await onSave({ note, follow_up_consultation_id: link ? followUp : undefined })) { setNote(''); setLink(false) } }
  return (
    <div style={{ marginBottom: '1rem' }}>
      <label htmlFor={`rv-${reportId}`}><strong>Clinical review note</strong></label><br />
      <textarea id={`rv-${reportId}`} rows={2} style={{ width: '100%' }} maxLength={3000} value={note} onChange={(e) => setNote(e.target.value)} />
      {followUp && <><label><input type="checkbox" checked={link} onChange={(e) => setLink(e.target.checked)} /> Link these findings to this consultation</label><br /></>}
      <Button disabled={note.trim().length < 3} onClick={save}>Mark reviewed</Button>
    </div>
  )
}

/** A patient corrects the details of their own upload, or withdraws it. */
function DocumentTools({ report: r, onChange }: { report: Report; onChange: () => void }) {
  const [f, setF] = useState<{ title: string; report_date: string; category: string; description: string; lab_name: string } | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [err, setErr] = useState('')
  const run = async (fn: () => Promise<unknown>) => { setErr(''); try { await fn(); setF(null); setConfirming(false); onChange() } catch (e) { setErr((e as Error).message) } }
  const start = () => setF({ title: r.title, report_date: r.report_date, category: r.category ?? 'other', description: r.description ?? '', lab_name: r.lab_name ?? '' })
  return (
    <div>
      {err && <Alert kind="error">{err}</Alert>}
      <p><Button variant="secondary" onClick={start}>Edit details</Button>{' '}<Button variant="secondary" onClick={() => setConfirming(true)}>Withdraw</Button></p>
      {f && (
        <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap', alignItems: 'end' }}>
          <FormField id={`e-${r.id}-title`} label="Title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
          <FormField id={`e-${r.id}-date`} label="Date" type="date" max={today()} value={f.report_date} onChange={(e) => setF({ ...f, report_date: e.target.value })} />
          <Select id={`e-${r.id}-cat`} label="Category" value={f.category} onChange={(v) => setF({ ...f, category: v })}>{CATEGORIES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
          <FormField id={`e-${r.id}-desc`} label="Description" maxLength={1000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
          <FormField id={`e-${r.id}-lab`} label="Lab or provider" value={f.lab_name} onChange={(e) => setF({ ...f, lab_name: e.target.value })} />
          <div style={{ marginBottom: '1rem' }}><Button disabled={f.title.trim().length < 2} onClick={() => run(() => patch(`/me/documents/${r.id}`, f))}>Save</Button>{' '}<Button variant="secondary" onClick={() => setF(null)}>Cancel</Button></div>
        </div>
      )}
      <Modal title={`Withdraw ${r.title}?`} open={confirming} onClose={() => setConfirming(false)}>
        <p>Doctors will no longer see it and it leaves your timeline. The clinic keeps a copy for its records. This cannot be undone here.</p>
        <Button onClick={() => run(() => post(`/me/documents/${r.id}/withdraw`))}>Withdraw it</Button>{' '}
      </Modal>
    </div>
  )
}
