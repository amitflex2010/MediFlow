import { useState } from 'react'
import { Alert, Button, Loading, Table } from '../components/ui'
import { del, post } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Profile { id: string; first_name: string; last_name: string | null; relationship: string }
interface Clinic { id: string; name: string; city: string | null }
interface Consent { id: string; clinic_id: string; clinic_name: string; city: string | null; created_at: string; expires_at: string | null; revoked_at: string | null; active: boolean }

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
          {pid && <Consents key={pid} pid={pid} />}
        </>
      )}
    </>
  )
}

function Consents({ pid }: { pid: string }) {
  const list = useLoad<Consent[]>(`/me/patients/${pid}/consents`)
  const clinics = useLoad<Clinic[]>('/clinic-directory')
  const [clinic, setClinic] = useState('')
  const [until, setUntil] = useState('')
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const run = async (fn: () => Promise<unknown>, ok: string) => { setErr(''); setMsg(''); try { await fn(); setMsg(ok); list.reload() } catch (x) { setErr((x as Error).message) } }
  const grant = () => run(() => post(`/me/patients/${pid}/consents`, { clinic_id: clinic, expires_at: until ? new Date(`${until}T23:59:59`).toISOString() : null }), 'Sharing enabled.')
  const rows = list.data ?? []
  return (
    <section aria-label="Sharing">
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || list.error) && <Alert kind="error">{err || list.error}</Alert>}
      <h2>Share with a clinic</h2>
      <div style={{ display: 'flex', gap: '1rem', alignItems: 'end', flexWrap: 'wrap' }}>
        <div><label htmlFor="rs-clinic">Clinic</label><br />
          <select id="rs-clinic" value={clinic} onChange={(e) => setClinic(e.target.value)}><option value="">Choose…</option>{clinics.data?.map((c) => <option key={c.id} value={c.id}>{c.name}{c.city ? `, ${c.city}` : ''}</option>)}</select></div>
        <div><label htmlFor="rs-until">Until (optional)</label><br /><input id="rs-until" type="date" value={until} onChange={(e) => setUntil(e.target.value)} /></div>
        <Button disabled={!clinic} onClick={grant}>Allow access</Button>
      </div>
      <h2>Current and past permissions</h2>
      <Table rows={rows} rowKey={(c) => c.id} empty="You have not shared your records with any clinic" columns={[
        { header: 'Clinic', cell: (c) => `${c.clinic_name}${c.city ? `, ${c.city}` : ''}` },
        { header: 'Given', cell: (c) => date(c.created_at) },
        { header: 'Until', cell: (c) => (c.expires_at ? date(c.expires_at) : 'Until I stop it') },
        { header: 'Status', cell: (c) => (c.active ? 'Active' : c.revoked_at ? 'Stopped' : 'Expired') },
        { header: 'Actions', cell: (c) => (c.active ? <Button variant="secondary" onClick={() => run(() => del(`/me/patients/${pid}/consents/${c.id}`), 'Sharing stopped.')}>Stop sharing</Button> : null) },
      ]} />
    </section>
  )
}
