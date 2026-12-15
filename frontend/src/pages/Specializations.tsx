import { useState, type FormEvent } from 'react'
import { Alert, Button, FormField, Loading, Table } from '../components/ui'
import { patch, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useLoad } from '../lib/useLoad'

interface Spec { id: string; name: string; parent_id: string | null; tenant_id: string | null }

export function Specializations() {
  const { role } = useAuth()
  const { data, error, loading, reload } = useLoad<Spec[]>('/specializations')
  const [name, setName] = useState('')
  const [parent, setParent] = useState('')
  const [err, setErr] = useState('')
  const platform = role === 'super_admin'
  const list = data ?? []
  const nameOf = (id: string | null) => list.find((s) => s.id === id)?.name ?? '—'

  const add = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try {
      await post(platform ? '/platform/specializations' : '/specializations', { name, parent_id: parent || null })
      setName(''); setParent(''); reload()
    } catch (x) { setErr((x as Error).message) }
  }
  const retire = async (s: Spec) => { await patch(platform ? `/platform/specializations/${s.id}` : `/specializations/${s.id}`, { status: 'inactive' }); reload() }

  return (
    <>
      <h1>Specializations</h1>
      {(error || err) && <Alert kind="error">{error || err}</Alert>}
      <form onSubmit={add} style={{ display: 'flex', gap: '.5rem', alignItems: 'end', flexWrap: 'wrap' }}>
        <FormField id="sp-name" label={platform ? 'New platform specialization' : 'New custom specialization'} required minLength={2} value={name} onChange={(e) => setName(e.target.value)} />
        <div style={{ marginBottom: '1rem' }}>
          <label htmlFor="sp-parent"><strong>Parent (optional)</strong></label><br />
          <select id="sp-parent" value={parent} onChange={(e) => setParent(e.target.value)}>
            <option value="">None (top level)</option>
            {list.filter((s) => !s.parent_id).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </div>
        <div style={{ marginBottom: '1rem' }}><Button type="submit">Add</Button></div>
      </form>
      {loading ? <Loading /> : (
        <Table rows={list} rowKey={(s) => s.id} columns={[
          { header: 'Name', cell: (s) => s.name },
          { header: 'Parent', cell: (s) => nameOf(s.parent_id) },
          { header: 'Scope', cell: (s) => (s.tenant_id ? 'Your organisation' : 'Platform') },
          { header: 'Actions', cell: (s) => (!s.tenant_id === platform ? <Button variant="secondary" onClick={() => retire(s)}>Retire</Button> : '—') },
        ]} />
      )}
    </>
  )
}
