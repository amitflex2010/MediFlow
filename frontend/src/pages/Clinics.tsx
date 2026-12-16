import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ClinicAiSwitch } from '../components/Ai'
import { Alert, Button, FormField, Loading, Modal, Table } from '../components/ui'
import { post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useLoad } from '../lib/useLoad'

interface Clinic { id: string; name: string; code: string; status: string; timezone: string; phone: string | null }

export function Clinics() {
  const { can } = useAuth()
  const { data, error, loading, reload } = useLoad<Clinic[]>('/clinics')
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState({ name: '', code: '', phone: '', timezone: 'Asia/Kolkata' })
  const [err, setErr] = useState('')
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })

  const create = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try {
      await post('/clinics', { ...form, phone: form.phone || null })
      setOpen(false); setForm({ name: '', code: '', phone: '', timezone: 'Asia/Kolkata' }); reload()
    } catch (x) { setErr((x as Error).message) }
  }

  return (
    <>
      <h1>Clinics</h1>
      {error && <Alert kind="error">{error}</Alert>}
      {can('clinic:manage') && <Button onClick={() => setOpen(true)}>New clinic</Button>}
      {loading ? <Loading /> : (
        <Table rows={data ?? []} rowKey={(c) => c.id} empty="No clinics yet" columns={[
          { header: 'Name', cell: (c) => c.name },
          { header: 'Code', cell: (c) => c.code },
          { header: 'Time zone', cell: (c) => c.timezone },
          { header: 'Phone', cell: (c) => c.phone ?? '—' },
          { header: 'Status', cell: (c) => c.status },
          ...(can('clinic:manage') ? [{ header: 'Actions', cell: (c: Clinic) => <Link to={`/clinics/${c.id}/edit`} aria-label={`Edit ${c.name}`}>Edit</Link> }, { header: 'AI assistance', cell: (c: Clinic) => <ClinicAiSwitch clinicId={c.id} name={c.name} /> }, { header: 'AI agents', cell: (c: Clinic) => <ClinicAiSwitch clinicId={c.id} name={c.name} field="agents_enabled" /> }] : []),
        ]} />
      )}
      <Modal title="New clinic" open={open} onClose={() => setOpen(false)}>
        <form onSubmit={create}>
          {err && <Alert kind="error">{err}</Alert>}
          <FormField id="c-name" label="Clinic name" required minLength={2} value={form.name} onChange={set('name')} />
          <FormField id="c-code" label="Code (letters, digits, - _)" required pattern="[A-Za-z0-9_-]{2,40}" value={form.code} onChange={set('code')} />
          <FormField id="c-phone" label="Phone" value={form.phone} onChange={set('phone')} />
          <FormField id="c-tz" label="Time zone" required value={form.timezone} onChange={set('timezone')} />
          <Button type="submit">Create clinic</Button>
        </form>
      </Modal>
    </>
  )
}
