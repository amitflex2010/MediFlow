import { useState, type FormEvent } from 'react'
import { reason } from '../components/ContactEdit'
import { Icon } from '../components/icons'
import { Avatar, Card, PageHead, Tabs } from '../components/portal'
import { Alert, Button, FormField, Loading, Modal } from '../components/ui'
import { patch, post } from '../lib/api'
import { ADDRESS } from '../lib/clinicForm'
import { EMERGENCY, toContactForm, toContactPatch } from '../lib/contactForm'
import { ageOn, formatDay, localToday } from '../lib/dates'
import { useLoad } from '../lib/useLoad'

interface Health { height_cm?: number | null; weight_kg?: number | null; known_allergies?: string | null; chronic_conditions?: string | null }
interface Profile {
  id: string; patient_number: string; relationship: string; first_name: string; last_name: string | null
  date_of_birth: string; gender: string; mobile: string | null; email: string | null
  address: Record<string, string | null>; emergency_contact: Record<string, string | null>; health_profile: Health
  blood_group: string | null; mobile_verified: boolean; email_verified: boolean; is_minor: boolean; profile_complete: boolean
}
interface ClinicEntry { id: string; name: string; city: string | null }

const BLOOD = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']
const GENDER: Record<string, string> = { female: 'Female', male: 'Male', other: 'Other', undisclosed: 'Prefer not to say' }
const fullName = (p: Profile) => `${p.first_name} ${p.last_name ?? ''}`.trim()

export function MyProfiles() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [activeId, setActiveId] = useState<string>('')
  const [msg, setMsg] = useState('')
  const [adding, setAdding] = useState(false)
  const list = profiles.data ?? []
  const active = list.find((p) => p.id === activeId) ?? list[0]

  return (
    <>
      <PageHead icon="people" title="My profiles" lead="Your details and the family members you book for." />
      {msg && <Alert kind="success">{msg}</Alert>}
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <div className="members" role="group" aria-label="Viewing profile">
            {list.map((p) => (
              <button key={p.id} type="button" className="member" aria-pressed={p.id === active?.id} onClick={() => { setMsg(''); setActiveId(p.id) }}>
                <Avatar name={fullName(p)} />
                <span>
                  <strong>{fullName(p)}</strong>
                  <small>{p.relationship === 'self' ? 'Me' : p.relationship} · {ageOn(p.date_of_birth)} yrs{p.is_minor ? ' · Minor' : ''}</small>
                </span>
              </button>
            ))}
            <button type="button" className="member add" onClick={() => setAdding(true)}><span className="avatar" aria-hidden="true"><Icon name="plus" /></span><strong>Add family member</strong></button>
          </div>
          {active && <ProfileView key={active.id} profile={active} onSaved={(m) => { setMsg(m); profiles.reload() }} />}
        </>
      )}
      <AddMember open={adding} onClose={() => setAdding(false)} onAdded={() => { setAdding(false); setMsg('Family member added.'); profiles.reload() }} />
    </>
  )
}

function ProfileView({ profile: p, onSaved }: { profile: Profile; onSaved: (m: string) => void }) {
  const facts: [string, string][] = [
    ['Date of birth', formatDay(p.date_of_birth, { dateStyle: 'medium' })], ['Age', String(ageOn(p.date_of_birth))],
    ['Gender', GENDER[p.gender] ?? p.gender], ['Blood group', p.blood_group ?? 'Not added'],
  ]
  return (
    <section aria-label="Profile details">
      <div className="card person">
        <Avatar name={fullName(p)} large />
        <div style={{ flex: '1 1 18rem', minWidth: 0 }}>
          <h2>{fullName(p)}</h2>
          <p className="chips">
            <span>Patient ID {p.patient_number}</span>
            <span>{p.relationship === 'self' ? 'Me' : p.relationship}</span>
            {p.is_minor && <span>Minor, managed by you</span>}
          </p>
          <dl className="facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
        </div>
      </div>
      {!p.profile_complete && <Alert kind="info">Profile incomplete: add an address and emergency contact.</Alert>}
      <Tabs label="Profile sections" tabs={[
        { id: 'contact', title: 'Contact and emergency', icon: 'phone', body: <ContactTab profile={p} onSaved={onSaved} /> },
        { id: 'health', title: 'Health', icon: 'heart', body: <HealthTab profile={p} onSaved={onSaved} /> },
        { id: 'clinics', title: 'My clinics', icon: 'clinic', body: <ClinicsTab profile={p} onSaved={onSaved} /> },
      ]} />
    </section>
  )
}

function ContactTab({ profile: p, onSaved }: { profile: Profile; onSaved: (m: string) => void }) {
  const [f, setF] = useState(() => toContactForm(p))
  const [err, setErr] = useState('')
  const [otp, setOtp] = useState<{ channel: 'mobile' | 'email'; code: string; dev?: string } | null>(null)

  const save = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try { await patch(`/me/patients/${p.id}`, toContactPatch(f)); onSaved('Profile saved.') } catch (x) { setErr(reason(x)) }
  }
  const startOtp = async (channel: 'mobile' | 'email') => {
    setErr('')
    try {
      const r = await post<{ dev_code?: string }>(`/me/patients/${p.id}/verify/request`, { channel })
      setOtp({ channel, code: '', dev: r.dev_code })
    } catch (x) { setErr((x as Error).message) }
  }
  const confirmOtp = async (e: FormEvent) => {
    e.preventDefault(); if (!otp) return
    try {
      await post(`/me/patients/${p.id}/verify/confirm`, { channel: otp.channel, code: otp.code })
      setOtp(null); onSaved(`${otp.channel === 'mobile' ? 'Mobile' : 'Email'} verified.`)
    } catch (x) { setErr((x as Error).message) }
  }
  const state = (channel: 'mobile' | 'email') => p[channel] && (
    <p style={{ margin: '-.5rem 0 1rem' }}>
      {p[`${channel}_verified`]
        ? <span className="pill good">Verified</span>
        : <><span className="pill warn">Not verified</span> <Button type="button" variant="secondary" onClick={() => startOtp(channel)}>Verify {channel}</Button></>}
    </p>
  )

  return (
    <>
      {err && <Alert kind="error">{err}</Alert>}
      <form onSubmit={save} className="stack">
        <Card title="Contact details" icon="mail">
          <div className="form-grid">
            <div><FormField id="p-mobile" label="Mobile" type="tel" value={f.mobile} onChange={(e) => setF({ ...f, mobile: e.target.value })} />{state('mobile')}</div>
            <div><FormField id="p-email" label="Email" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />{state('email')}</div>
          </div>
        </Card>
        <Card title="Address" icon="home">
          <div className="form-grid">
            {ADDRESS.map(([key, label]) => <FormField key={key} id={`p-${key}`} label={label} value={f.address[key]} onChange={(e) => setF({ ...f, address: { ...f.address, [key]: e.target.value } })} />)}
          </div>
        </Card>
        <Card title="Emergency contact" icon="bell">
          <div className="form-grid">
            {EMERGENCY.map(([key, label]) => <FormField key={key} id={`p-e-${key}`} label={label} value={f.emergency[key]} onChange={(e) => setF({ ...f, emergency: { ...f.emergency, [key]: e.target.value } })} />)}
          </div>
        </Card>
        <div><Button type="submit">Save profile</Button></div>
      </form>
      <Modal title={`Verify ${otp?.channel ?? ''}`} open={!!otp} onClose={() => setOtp(null)}>
        <form onSubmit={confirmOtp}>
          {otp?.dev && <Alert kind="info">Development only: your code is {otp.dev}</Alert>}
          <FormField id="otp" label="6-digit code" inputMode="numeric" pattern="\d{6}" required value={otp?.code ?? ''} onChange={(e) => setOtp(otp && { ...otp, code: e.target.value })} />
          <Button type="submit">Confirm</Button>
        </form>
      </Modal>
    </>
  )
}

function HealthTab({ profile: p, onSaved }: { profile: Profile; onSaved: (m: string) => void }) {
  const h = p.health_profile
  const [f, setF] = useState({
    blood_group: p.blood_group ?? '', height_cm: h.height_cm?.toString() ?? '', weight_kg: h.weight_kg?.toString() ?? '',
    known_allergies: h.known_allergies ?? '', chronic_conditions: h.chronic_conditions ?? '',
  })
  const [err, setErr] = useState('')
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const save = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    const num = (v: string) => (v.trim() ? Number(v) : null)
    try {
      await patch(`/me/patients/${p.id}`, {
        blood_group: f.blood_group || null,
        health_profile: { height_cm: num(f.height_cm), weight_kg: num(f.weight_kg), known_allergies: f.known_allergies.trim() || null, chronic_conditions: f.chronic_conditions.trim() || null },
      })
      onSaved('Health details saved.')
    } catch (x) { setErr(reason(x)) }
  }
  return (
    <Card title="Health details" icon="heart">
      {err && <Alert kind="error">{err}</Alert>}
      <form onSubmit={save}>
        <div className="form-grid">
          <div style={{ marginBottom: '1rem' }}>
            <label className="field-label" htmlFor="p-bg">Blood group</label>
            <select id="p-bg" value={f.blood_group} onChange={set('blood_group')}>
              <option value="">Not known</option>
              {BLOOD.map((b) => <option key={b}>{b}</option>)}
            </select>
          </div>
          <FormField id="p-height" label="Height (cm)" type="number" step="any" value={f.height_cm} onChange={set('height_cm')} />
          <FormField id="p-weight" label="Weight (kg)" type="number" step="any" value={f.weight_kg} onChange={set('weight_kg')} />
          <FormField id="p-allergy" label="Known allergies" maxLength={500} value={f.known_allergies} onChange={set('known_allergies')} />
          <FormField id="p-chronic" label="Long-term conditions" maxLength={500} value={f.chronic_conditions} onChange={set('chronic_conditions')} />
        </div>
        <Button type="submit">Save health details</Button>
      </form>
    </Card>
  )
}

function ClinicsTab({ profile: p, onSaved }: { profile: Profile; onSaved: (m: string) => void }) {
  const mine = useLoad<ClinicEntry[]>(`/me/patients/${p.id}/clinics`)
  const all = useLoad<ClinicEntry[]>('/clinic-directory')
  const [clinicId, setClinicId] = useState('')
  const [err, setErr] = useState('')
  const register = async () => {
    setErr('')
    try { await post(`/me/patients/${p.id}/clinic-registrations`, { clinic_id: clinicId }); setClinicId(''); mine.reload(); onSaved('Registered at clinic.') }
    catch (x) { setErr((x as Error).message) }
  }
  return (
    <div className="split">
      <Card title="Registered clinics" icon="clinic">
        {mine.data?.length === 0 ? <p className="muted">Not registered at a clinic yet.</p> : (
          <ul className="rows">{mine.data?.map((c) => <li key={c.id}><span className="row-main"><strong>{c.name}</strong><small>{c.city}</small></span></li>)}</ul>
        )}
      </Card>
      <Card title="Register at a clinic" icon="plus">
        {(err || mine.error) && <Alert kind="error">{err || mine.error}</Alert>}
        <div className="actions">
          <label htmlFor="clinic-pick" className="field-label">Clinic</label>
          <select id="clinic-pick" value={clinicId} onChange={(e) => setClinicId(e.target.value)}>
            <option value="">Select a clinic</option>
            {all.data?.map((c) => <option key={c.id} value={c.id}>{c.name}{c.city ? ` – ${c.city}` : ''}</option>)}
          </select>
          <Button disabled={!clinicId} onClick={register}>Register</Button>
        </div>
      </Card>
    </div>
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
        <div className="form-grid">
          <FormField id="m-first" label="First name" required value={f.first_name} onChange={(e) => setF({ ...f, first_name: e.target.value })} />
          <FormField id="m-last" label="Last name" value={f.last_name} onChange={(e) => setF({ ...f, last_name: e.target.value })} />
          <FormField id="m-dob" label="Date of birth" type="date" required max={localToday()} value={f.date_of_birth} onChange={(e) => setF({ ...f, date_of_birth: e.target.value })} />
          <div style={{ marginBottom: '1rem' }}>
            <label className="field-label" htmlFor="m-gender">Gender</label>
            <select id="m-gender" value={f.gender} onChange={(e) => setF({ ...f, gender: e.target.value })}>
              {Object.entries(GENDER).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
          <div style={{ marginBottom: '1rem' }}>
            <label className="field-label" htmlFor="m-rel">Relationship to you</label>
            <select id="m-rel" value={f.relationship} onChange={(e) => setF({ ...f, relationship: e.target.value })}>
              {['spouse', 'child', 'parent', 'sibling', 'other'].map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
          </div>
        </div>
        {ambiguous && (
          <label><input type="checkbox" checked={f.confirm_distinct} onChange={(e) => setF({ ...f, confirm_distinct: e.target.checked })} /> This is a different person</label>
        )}
        <p><Button type="submit">Add</Button></p>
      </form>
    </Modal>
  )
}
