import { useState, type FormEvent } from 'react'
import { Alert, Button, FormField, Loading, Modal, Table } from '../components/ui'
import { patch, post } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Tenant { id: string; name: string; slug: string; status: string }

export function Tenants() {
  const { data, error, loading, reload } = useLoad<Tenant[]>('/platform/tenants')
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState({ name: '', slug: '', owner_name: '', owner_email: '' })
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })

  const create = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try {
      const t = await post<{ activation_token?: string }>('/platform/tenants', form)
      setMsg(t.activation_token ? `Owner activation link (development only): ${location.origin}/activate?token=${t.activation_token}` : 'Tenant created; the owner will receive an invitation.')
      setOpen(false); setForm({ name: '', slug: '', owner_name: '', owner_email: '' }); reload()
    } catch (x) { setErr((x as Error).message) }
  }
  const setStatus = async (t: Tenant, status: string) => { await patch(`/platform/tenants/${t.id}/status`, { status }); reload() }

  return (
    <>
      <h1>Tenants</h1>
      {msg && <Alert kind="success">{msg}</Alert>}
      {error && <Alert kind="error">{error}</Alert>}
      <Button onClick={() => setOpen(true)}>New tenant</Button>
      {loading ? <Loading /> : (
        <Table rows={data ?? []} rowKey={(t) => t.id} empty="No tenants yet" columns={[
          { header: 'Name', cell: (t) => t.name },
          { header: 'Slug', cell: (t) => t.slug },
          { header: 'Status', cell: (t) => t.status },
          { header: 'Actions', cell: (t) => t.status === 'active'
            ? <Button variant="secondary" onClick={() => setStatus(t, 'suspended')}>Suspend</Button>
            : <Button variant="secondary" onClick={() => setStatus(t, 'active')}>Activate</Button> },
        ]} />
      )}
      <Modal title="New tenant" open={open} onClose={() => setOpen(false)}>
        <form onSubmit={create}>
          {err && <Alert kind="error">{err}</Alert>}
          <FormField id="t-name" label="Organisation name" required value={form.name} onChange={set('name')} />
          <FormField id="t-slug" label="Slug (lowercase letters, digits, hyphens)" required pattern="[a-z0-9][a-z0-9-]{1,78}[a-z0-9]" value={form.slug} onChange={set('slug')} />
          <FormField id="t-owner" label="Owner name" required value={form.owner_name} onChange={set('owner_name')} />
          <FormField id="t-email" label="Owner email" type="email" required value={form.owner_email} onChange={set('owner_email')} />
          <Button type="submit">Create tenant</Button>
        </form>
      </Modal>
    </>
  )
}
