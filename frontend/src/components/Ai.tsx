import { useState } from 'react'
import { post, put } from '../lib/api'
import { useLoad } from '../lib/useLoad'
import { Alert, Button } from './ui'

/** AI panels. Everything shown here is a draft until a doctor decides; nothing runs on its own. */

interface Status { available: boolean; clinic_enabled: boolean; patient_consented: boolean }
interface Output<T> { id: string; status: 'draft' | 'accepted'; model: string; created_at: string; content: T | null; input_note: string | null }
interface Source { ref: string; date: string; kind: string; title: string }
interface Summary { points: { heading: string; text: string; sources: Source[] }[]; missing_or_conflicting: string[]; dropped: number }
type NoteContent = Record<string, string>
interface Value { name: string; value: string; unit: string | null; ref_low: number | null; ref_high: number | null; ref_text: string | null; uncertain: boolean; why_uncertain: string | null }
interface Extraction { report_date: string | null; values: Value[]; unreadable: string[] }

const stamp = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
const why = (s: Status | null) => {
  if (!s) return ''
  if (!s.available) return 'AI assistance is not set up. Everything else works as usual.'
  if (!s.clinic_enabled) return 'AI assistance is switched off for this clinic.'
  if (!s.patient_consented) return 'The patient has not allowed AI assistance at this clinic.'
  return ''
}
const box = { border: '1px dashed #888', borderRadius: 6, padding: '0 1rem', marginBottom: '1rem' }

/** Loads the gates and the drafts for one appointment or report, and runs actions against them. */
function useAi<T>(base: string, kind: string) {
  const status = useLoad<Status>(`${base}/status`)
  const outputs = useLoad<(Output<T> & { kind: string })[]>(`${base}/outputs`)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const run = async (fn: () => Promise<unknown>) => {
    setErr(''); setBusy(true)
    try { await fn(); outputs.reload(); status.reload(); return true } catch (e) { setErr((e as Error).message); return false } finally { setBusy(false) }
  }
  const latest = outputs.data?.find((o) => o.kind === kind) ?? null
  const blocked = why(status.data)
  const problem = err || status.error || outputs.error
  return { latest, blocked, busy, problem, run, ready: !!status.data && !blocked && !busy }
}

const discard = (id: string) => post(`/ai/outputs/${id}/reject`)

export function HistorySummary({ appointmentId }: { appointmentId: string }) {
  const ai = useAi<Summary>(`/appointments/${appointmentId}/ai`, 'summary')
  const o = ai.latest
  const headings = [...new Set(o?.content?.points.map((p) => p.heading) ?? [])]
  return (
    <section aria-label="AI history summary" style={box}>
      <h2>History summary (AI)</h2>
      {ai.blocked && <p>{ai.blocked}</p>}
      {ai.problem && <Alert kind="error">{ai.problem}</Alert>}
      <p><Button variant="secondary" disabled={!ai.ready} onClick={() => ai.run(() => post(`/appointments/${appointmentId}/ai/summary`))}>{ai.busy ? 'Working…' : o ? 'Summarise again' : 'Summarise the records'}</Button></p>
      {o?.content && (
        <>
          <p><strong>{o.status === 'draft' ? 'AI draft — not checked' : 'Checked by you'}</strong> <small>({stamp(o.created_at)}, {o.model})</small></p>
          <p><small>It can be wrong or leave things out. Check each point against the records named under it.</small></p>
          {headings.map((h) => (
            <div key={h}><h3>{h}</h3>
              <ul>{o.content!.points.filter((p) => p.heading === h).map((p, i) => (
                <li key={i}>{p.text}<br /><small>From: {p.sources.map((s) => `${s.date} ${s.kind}: ${s.title}`).join('; ')}</small></li>
              ))}</ul>
            </div>
          ))}
          {o.content.points.length === 0 && <p>No points with a record behind them.</p>}
          {o.content.missing_or_conflicting.length > 0 && <><h3>Missing or conflicting</h3><ul>{o.content.missing_or_conflicting.map((m, i) => <li key={i}>{m}</li>)}</ul></>}
          {o.content.dropped > 0 && <p><small>{o.content.dropped} point(s) were left out because no record supported them.</small></p>}
          {o.status === 'draft' && (
            <p>
              <Button disabled={ai.busy} onClick={() => ai.run(() => post(`/ai/outputs/${o.id}/accept`, {}))}>I have checked this</Button>{' '}
              <Button variant="secondary" disabled={ai.busy} onClick={() => ai.run(() => discard(o.id))}>Discard</Button>
            </p>
          )}
        </>
      )}
    </section>
  )
}

export function NoteDraft({ appointmentId, version, dirty, labels, onAdded }: { appointmentId: string; version: number; dirty: boolean; labels: [string, string][]; onAdded: () => void }) {
  const ai = useAi<NoteContent>(`/appointments/${appointmentId}/ai`, 'note_draft')
  const [notes, setNotes] = useState('')
  const draft = ai.latest?.status === 'draft' ? ai.latest : null
  return (
    <section aria-label="AI note draft" style={box}>
      <h2>Draft the notes (AI)</h2>
      {ai.blocked && <p>{ai.blocked}</p>}
      {ai.problem && <Alert kind="error">{ai.problem}</Alert>}
      <label htmlFor="ai-rough">Rough notes</label><br />
      <textarea id="ai-rough" rows={3} style={{ width: '100%' }} maxLength={5000} value={notes} onChange={(e) => setNotes(e.target.value)} />
      <p><Button variant="secondary" disabled={!ai.ready || notes.trim().length < 10} onClick={() => ai.run(() => post(`/appointments/${appointmentId}/ai/note-draft`, { notes }))}>{ai.busy ? 'Working…' : 'Sort into fields'}</Button></p>
      {draft?.content && <DraftFields key={draft.id} draft={draft} labels={labels} busy={ai.busy} dirty={dirty}
        onAccept={async (fields) => { if (await ai.run(() => post(`/ai/outputs/${draft.id}/accept`, { version, fields }))) { setNotes(''); onAdded() } }}
        onDiscard={() => ai.run(() => discard(draft.id))} />}
    </section>
  )
}

function DraftFields({ draft, labels, busy, dirty, onAccept, onDiscard }: { draft: Output<NoteContent>; labels: [string, string][]; busy: boolean; dirty: boolean; onAccept: (f: NoteContent) => void; onDiscard: () => void }) {
  const [text, setText] = useState<NoteContent>(draft.content ?? {})
  const [skip, setSkip] = useState<string[]>([])
  const rows = labels.filter(([k]) => k in (draft.content ?? {}))
  const chosen = Object.fromEntries(rows.filter(([k]) => !skip.includes(k) && text[k].trim()).map(([k]) => [k, text[k]]))
  return (
    <div>
      <p><strong>AI draft — review before adding</strong> <small>({stamp(draft.created_at)}, {draft.model})</small></p>
      <details><summary>Your notes as written</summary><p style={{ whiteSpace: 'pre-wrap' }}>{draft.input_note}</p></details>
      {rows.map(([k, label]) => (
        <div key={k} style={{ marginBottom: '.5rem' }}>
          <label><input type="checkbox" checked={!skip.includes(k)} onChange={(e) => setSkip(e.target.checked ? skip.filter((x) => x !== k) : [...skip, k])} /> <strong>{label}</strong></label><br />
          <textarea aria-label={`${label} draft`} rows={2} style={{ width: '100%' }} value={text[k]} onChange={(e) => setText({ ...text, [k]: e.target.value })} />
        </div>
      ))}
      {rows.length === 0 && <p>Nothing in the notes fitted a field.</p>}
      {dirty && <p><small>Save your own changes first, then add the draft.</small></p>}
      <p>
        <Button disabled={busy || dirty || Object.keys(chosen).length === 0} onClick={() => onAccept(chosen)}>Add chosen to the form</Button>{' '}
        <Button variant="secondary" disabled={busy} onClick={onDiscard}>Discard</Button>
      </p>
      <p><small>Added after anything already in a field. Nothing is replaced, and no diagnosis or prescription is created.</small></p>
    </div>
  )
}

export function ReportExtraction({ reportId, onRecorded }: { reportId: string; onRecorded: () => void }) {
  const [open, setOpen] = useState(false)
  if (!open) return <p><Button variant="secondary" onClick={() => setOpen(true)}>Read values with AI</Button></p>
  return <ExtractionPanel reportId={reportId} onRecorded={onRecorded} onClose={() => setOpen(false)} />
}

function ExtractionPanel({ reportId, onRecorded, onClose }: { reportId: string; onRecorded: () => void; onClose: () => void }) {
  const ai = useAi<Extraction>(`/reports/${reportId}/ai`, 'lab_extraction')
  const o = ai.latest
  return (
    <section aria-label="AI values from report" style={box}>
      <h4>Values read from the file (AI)</h4>
      {ai.blocked && <p>{ai.blocked}</p>}
      {ai.problem && <Alert kind="error">{ai.problem}</Alert>}
      <p><small>The whole file is sent to the AI service, including any name printed on it.</small></p>
      <p>
        <Button variant="secondary" disabled={!ai.ready} onClick={() => ai.run(() => post(`/reports/${reportId}/ai/extraction`))}>{ai.busy ? 'Reading…' : o ? 'Read again' : 'Read the file'}</Button>{' '}
        <Button variant="secondary" onClick={onClose}>Close</Button>
      </p>
      {o?.status === 'accepted' && <p>The values you chose were recorded ({stamp(o.created_at)}).</p>}
      {o?.status === 'draft' && o.content && <Lines key={o.id} draft={o.content} busy={ai.busy}
        onAccept={async (results) => { if (await ai.run(() => post(`/ai/outputs/${o.id}/accept`, { results }))) onRecorded() }}
        onDiscard={() => ai.run(() => discard(o.id))} />}
    </section>
  )
}

interface Line { use: boolean; verified: boolean; name: string; value: string; unit: string; ref_low: string; ref_high: string; ref_text: string }

function Lines({ draft, busy, onAccept, onDiscard }: { draft: Extraction; busy: boolean; onAccept: (r: unknown[]) => void; onDiscard: () => void }) {
  const [lines, setLines] = useState<Line[]>(() => draft.values.map((v) => ({
    use: !v.uncertain, verified: false, name: v.name, value: v.value, unit: v.unit ?? '',
    ref_low: v.ref_low?.toString() ?? '', ref_high: v.ref_high?.toString() ?? '', ref_text: v.ref_text ?? '',
  })))
  const set = (i: number, change: Partial<Line>) => setLines(lines.map((l, j) => (j === i ? { ...l, ...change } : l)))
  const num = (s: string) => (s.trim() === '' ? undefined : Number(s))
  const chosen = lines.map((l, index) => ({ ...l, index })).filter((l) => l.use && l.name.trim() && l.value.trim())
  const unchecked = chosen.some((l) => draft.values[l.index].uncertain && !l.verified)
  const cell = (i: number, k: 'name' | 'value' | 'unit' | 'ref_low' | 'ref_high', label: string, width: number) =>
    <label style={{ display: 'inline-block', marginRight: '.5rem' }}>{label}<br /><input aria-label={`${label}, line ${i + 1}`} style={{ width }} value={lines[i][k]} onChange={(e) => set(i, { [k]: e.target.value })} /></label>
  return (
    <div>
      <p><strong>AI draft — nothing is recorded yet</strong>{draft.report_date ? ` · date printed: ${draft.report_date}` : ''}. Compare with the original file.</p>
      {draft.values.map((v, i) => (
        <fieldset key={i} style={{ marginBottom: '.5rem' }}>
          <legend><label><input type="checkbox" checked={lines[i].use} onChange={(e) => set(i, { use: e.target.checked })} /> Record line {i + 1}</label></legend>
          {cell(i, 'name', 'Test', 180)}{cell(i, 'value', 'Value', 90)}{cell(i, 'unit', 'Unit', 90)}{cell(i, 'ref_low', 'Range low', 80)}{cell(i, 'ref_high', 'Range high', 80)}
          {v.ref_text && <small>Range as printed: {v.ref_text}</small>}
          {v.uncertain && (
            <p><strong>Uncertain:</strong> {v.why_uncertain ?? 'check this line'}<br />
              <label><input type="checkbox" checked={lines[i].verified} onChange={(e) => set(i, { verified: e.target.checked })} /> I checked this against the report</label></p>
          )}
        </fieldset>
      ))}
      {draft.values.length === 0 && <p>No values were found.</p>}
      {draft.unreadable.length > 0 && <p><strong>Could not read:</strong> {draft.unreadable.join('; ')}</p>}
      <p>
        <Button disabled={busy || chosen.length === 0 || unchecked} onClick={() => onAccept(chosen.map((l) => ({
          index: l.index, verified: l.verified, name: l.name.trim(), value: l.value.trim(), unit: l.unit.trim() || undefined,
          ref_low: num(l.ref_low), ref_high: num(l.ref_high), ref_text: l.ref_text || undefined,
        })))}>Record chosen values</Button>{' '}
        <Button variant="secondary" disabled={busy} onClick={onDiscard}>Discard</Button>
      </p>
    </div>
  )
}

export function ClinicAiSwitch({ clinicId, name, field = 'enabled' }: { clinicId: string; name: string; field?: 'enabled' | 'agents_enabled' }) {
  const setting = useLoad<{ enabled: boolean; agents_enabled: boolean; available: boolean }>(`/ai/clinic-setting?clinic_id=${clinicId}`)
  const [err, setErr] = useState('')
  const on = !!setting.data?.[field]
  const what = field === 'enabled' ? 'AI' : 'AI agents'
  const flip = async () => {
    setErr('')
    try { await put('/ai/clinic-setting', { clinic_id: clinicId, [field]: !on }); setting.reload() } catch (e) { setErr((e as Error).message) }
  }
  if (!setting.data) return <span>{setting.error || '…'}</span>
  return (
    <>
      {on ? 'On' : 'Off'}{' '}
      <Button variant="secondary" onClick={flip} aria-label={`${on ? 'Switch off' : 'Switch on'} ${what} for ${name}`}>{on ? 'Switch off' : 'Switch on'}</Button>
      {field === 'enabled' && !setting.data.available && <><br /><small>No AI service is set up yet.</small></>}
      {err && <Alert kind="error">{err}</Alert>}
    </>
  )
}

interface Choice { clinic_id: string; clinic_name: string; granted: boolean; ai_offered: boolean; agents_granted: boolean; agents_offered: boolean }

export function AiConsents({ patientId }: { patientId: string }) {
  const list = useLoad<Choice[]>(`/me/patients/${patientId}/ai-consents`)
  const [err, setErr] = useState('')
  const set = async (clinic: string, body: { granted: boolean } | { agents: boolean }) => {
    setErr('')
    try { await put(`/me/patients/${patientId}/ai-consents/${clinic}`, body); list.reload() } catch (e) { setErr((e as Error).message) }
  }
  const builtIn = list.data?.filter((c) => c.ai_offered || c.granted) ?? []
  const agents = list.data?.filter((c) => c.agents_offered || c.agents_granted) ?? []
  const row = (clinic: Choice, on: boolean, what: string, flip: () => void) => (
    <li key={clinic.clinic_id}>{clinic.clinic_name}: <strong>{on ? 'Allowed' : 'Not allowed'}</strong>{' '}
      <Button variant="secondary" aria-label={`${on ? 'Stop' : 'Allow'} ${what} at ${clinic.clinic_name}`} onClick={flip}>{on ? 'Stop' : 'Allow'}</Button></li>
  )
  return (
    <section aria-label="AI assistance">
      <h2>AI assistance</h2>
      <p>If you allow it, your doctor at that clinic may use an AI service run by another company (OpenAI) to summarise your records, tidy up their notes and read values from your reports. Parts of your records, and report files with your name on them, are sent to that company. A doctor checks everything before it is used. It also lets the assistant send a question you type to that company, only to work out its topic. You can say no and still get the same care, and you can change your mind at any time.</p>
      {(err || list.error) && <Alert kind="error">{err || list.error}</Alert>}
      {list.data && builtIn.length === 0 && <p>None of your clinics uses AI assistance.</p>}
      <ul>{builtIn.map((c) => row(c, c.granted, 'AI assistance', () => set(c.clinic_id, { granted: !c.granted })))}</ul>
      {agents.length > 0 && <>
        <h3>Staff AI agents</h3>
        <p>Separately from the above: if you allow it, your treating doctor may let their own AI app read the records about you that they can see there, including any you have shared from other clinics. What it reads is sent to whichever company runs that app, which may not be OpenAI.</p>
        <ul>{agents.map((c) => row(c, c.agents_granted, 'AI agents', () => set(c.clinic_id, { agents: !c.agents_granted })))}</ul>
      </>}
    </section>
  )
}
