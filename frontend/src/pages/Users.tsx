import { useState, type FormEvent } from 'react'
import { Alert, Button, FormField, Loading, Modal, Table } from '../components/ui'
import { patch, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useLoad } from '../lib/useLoad'

interface User { id: string; email: string; full_name: string; status: string; phone?: string | null; designation?: string | null; memberships: { clinic_id: string | null; role: string }[] }
interface Clinic { id: string; name: string }

export function Users() {
  const { me } = useAuth()
  const users = useLoad<User[]>('/users')
  const clinics = useLoad<Clinic[]>('/clinics')
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState({ email: '', full_name: '', role: 'receptionist', clinic_id: '' })
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const clinicName = (id: string | null) => (id ? clinics.data?.find((c) => c.id === id)?.name ?? 'Unknown clinic' : 'All clinics')

  const create = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try {
      const u = await post<{ activation_token?: string }>('/users', {
        email: form.email, full_name: form.full_name, role: form.role,
        clinic_ids: form.clinic_id ? [form.clinic_id] : [],
      })
      setMsg(u.activation_token ? `Activation link (development only): ${location.origin}/activate?token=${u.activation_token}` : 'User invited.')
      setOpen(false); setForm({ email: '', full_name: '', role: 'receptionist', clinic_id: '' }); users.reload()
    } catch (x) { setErr((x as Error).message) }
  }
  const setStatus = async (u: User, status: string) => { await patch(`/users/${u.id}/status`, { status }); users.reload() }
  const revoke = async (u: User) => { await post(`/users/${u.id}/revoke-sessions`); setMsg(`Sessions revoked for ${u.email}.`) }

  return (
    <>
      <h1>Users</h1>
      {msg && <Alert kind="success">{msg}</Alert>}
      {users.error && <Alert kind="error">{users.error}</Alert>}
      <Button onClick={() => setOpen(true)}>Invite user</Button>
      {users.loading ? <Loading /> : (
        <Table rows={users.data ?? []} rowKey={(u) => u.id} empty="No users" columns={[
          { header: 'Name', cell: (u) => u.full_name },
          { header: 'Email', cell: (u) => u.email },
          { header: 'Phone / role title', cell: (u) => [u.phone, u.designation].filter(Boolean).join(' · ') || '—' },
          { header: 'Roles', cell: (u) => u.memberships.map((m) => `${m.role.replace('_', ' ')} – ${clinicName(m.clinic_id)}`).join('; ') },
          { header: 'Status', cell: (u) => u.status },
          { header: 'Actions', cell: (u) => u.id === me?.id || u.status === 'pending' ? '—' : (
            <>
              {u.status === 'active'
                ? <Button variant="secondary" onClick={() => setStatus(u, 'suspended')}>Suspend</Button>
                : <Button variant="secondary" onClick={() => setStatus(u, 'active')}>Reactivate</Button>}{' '}
              <Button variant="secondary" onClick={() => revoke(u)}>Sign out everywhere</Button>
            </>
          ) },
        ]} />
      )}
      <Modal title="Invite user" open={open} onClose={() => setOpen(false)}>
        <form onSubmit={create}>
          {err && <Alert kind="error">{err}</Alert>}
          <FormField id="u-name" label="Full name" required minLength={2} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
          <FormField id="u-email" label="Email" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          <div style={{ marginBottom: '1rem' }}>
            <label htmlFor="u-role"><strong>Role</strong></label><br />
            <select id="u-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              <option value="receptionist">Receptionist</option>
              <option value="doctor">Doctor</option>
              <option value="clinic_admin">Clinic admin</option>
            </select>
          </div>
          <div style={{ marginBottom: '1rem' }}>
            <label htmlFor="u-clinic"><strong>Clinic</strong>{form.role === 'clinic_admin' ? ' (leave empty for all clinics)' : ''}</label><br />
            <select id="u-clinic" required={form.role !== 'clinic_admin'} value={form.clinic_id} onChange={(e) => setForm({ ...form, clinic_id: e.target.value })}>
              <option value="">{form.role === 'clinic_admin' ? 'All clinics' : 'Select a clinic'}</option>
              {clinics.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          <Button type="submit">Send invitation</Button>
        </form>
      </Modal>
    </>
  )
}
