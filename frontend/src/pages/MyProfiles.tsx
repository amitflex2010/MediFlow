import { useState, type FormEvent } from 'react'
import { Alert, Button, FormField, Loading, Modal } from '../components/ui'
import { patch, post } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Profile {
  id: string; patient_number: string; relationship: string; first_name: string; last_name: string | null
  date_of_birth: string; gender: string; mobile: string | null; email: string | null
  address: { line1?: string; city?: string }; emergency_contact: { name?: string; mobile?: string }
  blood_group: string | null; mobile_verified: boolean; email_verified: boolean; is_minor: boolean; profile_complete: boolean
}
interface ClinicEntry { id: string; name: string; city: string | null }

const label = (p: Profile) => `${p.first_name} ${p.last_name ?? ''}`.trim() + (p.relationship === 'self' ? ' (me)' : ` (${p.relationship})`)

export function MyProfiles() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [activeId, setActiveId] = useState<string>('')
  const [msg, setMsg] = useState('')
  const [adding, setAdding] = useState(false)
  const list = profiles.data ?? []
  const active = list.find((p) => p.id === activeId) ?? list[0]

  return (
    <>
      <h1>My profiles</h1>
      {msg && <Alert kind="success">{msg}</Alert>}
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <div style={{ display: 'flex', gap: '1rem', alignItems: 'end', flexWrap: 'wrap', marginBottom: '1rem' }}>
            <div>
              <label htmlFor="active-profile"><strong>Viewing profile</strong></label><br />
              <select id="active-profile" value={active?.id ?? ''} onChange={(e) => setActiveId(e.target.value)}>
                {list.map((p) => <option key={p.id} value={p.id}>{label(p)}</option>)}
              </select>
            </div>
            <Button variant="secondary" onClick={() => setAdding(true)}>Add family member</Button>
          </div>
          {active && <ProfileEditor key={active.id} profile={active} onSaved={(m) => { setMsg(m); profiles.reload() }} />}
        </>
      )}
      <AddMember open={adding} onClose={() => setAdding(false)} onAdded={() => { setAdding(false); setMsg('Family member added.'); profiles.reload() }} />
    </>
  )
}

function ProfileEditor({ profile, onSaved }: { profile: Profile; onSaved: (m: string) => void }) {
  const [f, setF] = useState({
    mobile: profile.mobile ?? '', email: profile.email ?? '', line1: profile.address.line1 ?? '', city: profile.address.city ?? '',
    ec_name: profile.emergency_contact.name ?? '', ec_mobile: profile.emergency_contact.mobile ?? '', blood_group: profile.blood_group ?? '',
  })
  const [err, setErr] = useState('')
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const clinics = useLoad<ClinicEntry[]>('/clinic-directory')
  const [clinicId, setClinicId] = useState('')
  const [otp, setOtp] = useState<{ channel: 'mobile' | 'email'; code: string; dev?: string } | null>(null)

  const save = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try {
      await patch(`/me/patients/${profile.id}`, {
        mobile: f.mobile || null, email: f.email || null,
        address: { line1: f.line1 || null, city: f.city || null },
        emergency_contact: { name: f.ec_name || null, mobile: f.ec_mobile || null },
        blood_group: f.blood_group || null,
      })
      onSaved('Profile saved.')
    } catch (x) { setErr((x as Error).message) }
  }
  const startOtp = async (channel: 'mobile' | 'email') => {
    setErr('')
    try {
      const r = await post<{ dev_code?: string }>(`/me/patients/${profile.id}/verify/request`, { channel })
      setOtp({ channel, code: '', dev: r.dev_code })
    } catch (x) { setErr((x as Error).message) }
  }
  const confirmOtp = async (e: FormEvent) => {
    e.preventDefault(); if (!otp) return
    try {
      await post(`/me/patients/${profile.id}/verify/confirm`, { channel: otp.channel, code: otp.code })
      setOtp(null); onSaved(`${otp.channel} verified.`)
    } catch (x) { setErr((x as Error).message) }
  }
  const register = async () => {
    setErr('')
    try { await post(`/me/patients/${profile.id}/clinic-registrations`, { clinic_id: clinicId }); onSaved('Registered at clinic.') }
    catch (x) { setErr((x as Error).message) }
  }

  return (
    <section aria-label="Profile details">
      <p>
        <strong>{label(profile)}</strong> · Patient ID <code>{profile.patient_number}</code> · born {profile.date_of_birth}
        {profile.is_minor ? ' · minor (managed by you)' : ''}
        {!profile.profile_complete && ' · Profile incomplete: add address and emergency contact'}
      </p>
      {err && <Alert kind="error">{err}</Alert>}
      <form onSubmit={save} style={{ maxWidth: 420 }}>
        <FormField id="p-mobile" label={`Mobile ${profile.mobile ? (profile.mobile_verified ? '(verified)' : '(not verified)') : ''}`} value={f.mobile} onChange={set('mobile')} />
        {profile.mobile && !profile.mobile_verified && <p><Button type="button" variant="secondary" onClick={() => startOtp('mobile')}>Verify mobile</Button></p>}
        <FormField id="p-email" label={`Email ${profile.email ? (profile.email_verified ? '(verified)' : '(not verified)') : ''}`} type="email" value={f.email} onChange={set('email')} />
        {profile.email && !profile.email_verified && <p><Button type="button" variant="secondary" onClick={() => startOtp('email')}>Verify email</Button></p>}
        <FormField id="p-line1" label="Address" value={f.line1} onChange={set('line1')} />
        <FormField id="p-city" label="City" value={f.city} onChange={set('city')} />
        <FormField id="p-ecn" label="Emergency contact name" value={f.ec_name} onChange={set('ec_name')} />
        <FormField id="p-ecm" label="Emergency contact mobile" value={f.ec_mobile} onChange={set('ec_mobile')} />
        <FormField id="p-bg" label="Blood group (A+, O-, …)" value={f.blood_group} onChange={set('blood_group')} />
        <Button type="submit">Save profile</Button>
      </form>

      <h2 style={{ marginTop: '2rem' }}>Register at a clinic</h2>
      <div style={{ display: 'flex', gap: '.5rem', alignItems: 'end' }}>
        <div>
          <label htmlFor="clinic-pick"><strong>Clinic</strong></label><br />
          <select id="clinic-pick" value={clinicId} onChange={(e) => setClinicId(e.target.value)}>
            <option value="">Select a clinic</option>
            {clinics.data?.map((c) => <option key={c.id} value={c.id}>{c.name}{c.city ? ` – ${c.city}` : ''}</option>)}
          </select>
        </div>
        <Button disabled={!clinicId} onClick={register}>Register</Button>
      </div>

      <Modal title={`Verify ${otp?.channel ?? ''}`} open={!!otp} onClose={() => setOtp(null)}>
        <form onSubmit={confirmOtp}>
          {otp?.dev && <Alert kind="info">Development only: your code is {otp.dev}</Alert>}
          <FormField id="otp" label="6-digit code" inputMode="numeric" pattern="\d{6}" required value={otp?.code ?? ''} onChange={(e) => setOtp(otp && { ...otp, code: e.target.value })} />
          <Button type="submit">Confirm</Button>
        </form>
      </Modal>
    </section>
  )
}

function AddMember({ open, onClose, onAdded }: { open: boolean; onClose: () => void; onAdded: () => void }) {
  const [f, setF] = useState({ first_name: '', last_name: '', date_of_birth: '', gender: 'female', relationship: 'child', confirm_distinct: false })
  const [err, setErr] = useState('')
  const [ambiguous, setAmbiguous] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try {
      await post('/me/patients', { ...f, last_name: f.last_name || null })
      onAdded()
    } catch (x) {
      const m = (x as Error).message
      setErr(m)
      if ((x as { code?: string }).code === 'possible_duplicate') setAmbiguous(true)
    }
  }
  return (
    <Modal title="Add family member" open={open} onClose={onClose}>
      <form onSubmit={submit}>
        {err && <Alert kind="error">{err}</Alert>}
        <FormField id="m-first" label="First name" required value={f.first_name} onChange={(e) => setF({ ...f, first_name: e.target.value })} />
        <FormField id="m-last" label="Last name" value={f.last_name} onChange={(e) => setF({ ...f, last_name: e.target.value })} />
        <FormField id="m-dob" label="Date of birth" type="date" required value={f.date_of_birth} onChange={(e) => setF({ ...f, date_of_birth: e.target.value })} />
        <div style={{ marginBottom: '1rem' }}>
          <label htmlFor="m-gender"><strong>Gender</strong></label><br />
          <select id="m-gender" value={f.gender} onChange={(e) => setF({ ...f, gender: e.target.value })}>
            <option value="female">Female</option><option value="male">Male</option><option value="other">Other</option><option value="undisclosed">Prefer not to say</option>
          </select>
        </div>
        <div style={{ marginBottom: '1rem' }}>
          <label htmlFor="m-rel"><strong>Relationship to you</strong></label><br />
          <select id="m-rel" value={f.relationship} onChange={(e) => setF({ ...f, relationship: e.target.value })}>
            {['spouse', 'child', 'parent', 'sibling', 'other'].map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </div>
        {ambiguous && (
          <label><input type="checkbox" checked={f.confirm_distinct} onChange={(e) => setF({ ...f, confirm_distinct: e.target.checked })} /> This is a different person</label>
        )}
        <p><Button type="submit">Add</Button></p>
      </form>
    </Modal>
  )
}
