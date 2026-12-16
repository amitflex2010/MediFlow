import { useState } from 'react'
import { AiConsents } from '../components/Ai'
import { Alert, Button, Loading, Table } from '../components/ui'
import { del, post } from '../lib/api'
import { RECORD_TYPES, typeLabel } from '../lib/recordTypes'
import { useLoad } from '../lib/useLoad'

interface Profile { id: string; first_name: string; last_name: string | null; relationship: string; records_open?: boolean }
interface Clinic { id: string; name: string; city: string | null }
interface Consent { id: string; clinic_id: string; clinic_name: string; city: string | null; created_at: string; expires_at: string | null; revoked_at: string | null; active: boolean; purpose: string | null; record_types: string[] | null }
interface Access { at: string; who: string; clinic: string | null; action: string }

const name = (p: Profile) => `${p.first_name} ${p.last_name ?? ''}`.trim() + (p.relationship === 'self' ? ' (me)' : ` (${p.relationship})`)
const date = (iso: string) => new Date(iso).toLocaleDateString([], { dateStyle: 'medium' })

/** The patient decides which other clinics may see the records held elsewhere. */
export function RecordSharing() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [pick, setPick] = useState('')
  const pid = pick || profiles.data?.[0]?.id || ''
  return (
    <>
      <h1>Record sharing</h1>
      <p>By default each clinic sees only its own records about you. Here you can let a clinic's doctors also see records from your visits at other clinics. You can stop sharing at any time.</p>
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <label htmlFor="rs-profile"><strong>Profile</strong></label><br />
          <select id="rs-profile" value={pid} onChange={(e) => setPick(e.target.value)}>{profiles.data?.map((p) => <option key={p.id} value={p.id}>{name(p)}</option>)}</select>
          {pid && <Consents key={pid} pid={pid} closed={profiles.data?.find((p) => p.id === pid)?.records_open === false} />}
          {pid && !(profiles.data?.find((p) => p.id === pid)?.records_open === false) && <AiConsents key={`ai-${pid}`} patientId={pid} />}
          {pid && !(profiles.data?.find((p) => p.id === pid)?.records_open === false) && <AccessHistory key={`a-${pid}`} pid={pid} />}
        </>
      )}
    </>
  )
}

function Consents({ pid, closed }: { pid: string; closed: boolean }) {
  const list = useLoad<Consent[]>(`/me/patients/${pid}/consents`)
  const clinics = useLoad<Clinic[]>('/clinic-directory')
  const [clinic, setClinic] = useState('')
  const [until, setUntil] = useState('')
  const [purpose, setPurpose] = useState('')
  const [types, setTypes] = useState<string[]>(RECORD_TYPES.map(([k]) => k))
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const run = async (fn: () => Promise<unknown>, ok: string) => { setErr(''); setMsg(''); try { await fn(); setMsg(ok); list.reload() } catch (x) { setErr((x as Error).message) } }
  const grant = () => run(() => post(`/me/patients/${pid}/consents`, { clinic_id: clinic, purpose: purpose.trim(), record_types: types.length === RECORD_TYPES.length ? null : types, expires_at: until ? new Date(`${until}T23:59:59`).toISOString() : null }), 'Sharing enabled.')
  const rows = list.data ?? []
  return (
    <section aria-label="Sharing">
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || list.error) && <Alert kind="error">{err || list.error}</Alert>}
      {closed ? <Alert kind="info">This person is now an adult. Nothing new can be shared from this account, but you can still stop an existing share.</Alert> : <>
      <h2>Share with a clinic</h2>
      <div style={{ display: 'flex', gap: '1rem', alignItems: 'end', flexWrap: 'wrap' }}>
        <div><label htmlFor="rs-clinic">Clinic</label><br />
          <select id="rs-clinic" value={clinic} onChange={(e) => setClinic(e.target.value)}><option value="">Choose…</option>{clinics.data?.map((c) => <option key={c.id} value={c.id}>{c.name}{c.city ? `, ${c.city}` : ''}</option>)}</select></div>
        <div><label htmlFor="rs-until">Until (optional)</label><br /><input id="rs-until" type="date" value={until} onChange={(e) => setUntil(e.target.value)} /></div>
        <div><label htmlFor="rs-purpose">Why are you sharing?</label><br /><input id="rs-purpose" maxLength={300} value={purpose} onChange={(e) => setPurpose(e.target.value)} /></div>
      </div>
      <fieldset style={{ margin: '1rem 0' }}>
        <legend>What to share</legend>
        {RECORD_TYPES.map(([k, label]) => (
          <label key={k} style={{ display: 'inline-block', marginRight: '1rem' }}>
            <input type="checkbox" disabled={k === 'allergies'} checked={k === 'allergies' || types.includes(k)} onChange={(e) => setTypes(e.target.checked ? [...types, k] : types.filter((t) => t !== k))} /> {label}
          </label>
        ))}
        <p><small>Allergies are always included, so that a doctor is warned before prescribing something you react to. Leaving other things out means the doctor may miss something relevant.</small></p>
      </fieldset>
      <Button disabled={!clinic || purpose.trim().length < 3} onClick={grant}>Allow access</Button>
      </>}
      <h2>Current and past permissions</h2>
      <Table rows={rows} rowKey={(c) => c.id} empty="You have not shared your records with any clinic" columns={[
        { header: 'Clinic', cell: (c) => `${c.clinic_name}${c.city ? `, ${c.city}` : ''}` },
        { header: 'Given', cell: (c) => date(c.created_at) },
        { header: 'Purpose', cell: (c) => c.purpose ?? '—' },
        { header: 'Shares', cell: (c) => (c.record_types ? c.record_types.map(typeLabel).join(', ') : 'Everything') },
        { header: 'Until', cell: (c) => (c.expires_at ? date(c.expires_at) : 'Until I stop it') },
        { header: 'Status', cell: (c) => (c.active ? 'Active' : c.revoked_at ? 'Stopped' : 'Expired') },
        { header: 'Actions', cell: (c) => (c.active ? <Button variant="secondary" onClick={() => run(() => del(`/me/patients/${pid}/consents/${c.id}`), 'Sharing stopped.')}>Stop sharing</Button> : null) },
      ]} />
    </section>
  )
}

function AccessHistory({ pid }: { pid: string }) {
  const list = useLoad<Access[]>(`/me/patients/${pid}/access-history`)
  const rows = (list.data ?? []).map((r, i) => ({ ...r, key: `${r.at}-${i}` }))
  return (
    <section aria-label="Access history">
      <h2>Who has opened your records</h2>
      {list.error && <Alert kind="error">{list.error}</Alert>}
      <Table rows={rows} rowKey={(r) => r.key} empty="No one from a clinic has opened these records yet" columns={[
        { header: 'When', cell: (r) => new Date(r.at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) },
        { header: 'Who', cell: (r) => r.who },
        { header: 'Clinic', cell: (r) => r.clinic ?? '—' },
        { header: 'What', cell: (r) => r.action },
      ]} />
    </section>
  )
}
