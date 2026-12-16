import { useState } from 'react'
import { Alert, Button, Table } from '../components/ui'
import { del, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useLoad } from '../lib/useLoad'

interface Key { id: string; name: string; can_act: boolean; expires_at: string; last_used_at: string | null; active: boolean }

const day = (iso: string) => new Date(iso).toLocaleDateString([], { dateStyle: 'medium' })

export function AgentKeys() {
  const patient = useAuth().can('patient:self')
  const list = useLoad<Key[]>('/agent-keys')
  const [name, setName] = useState('')
  const [canAct, setCanAct] = useState(false)
  const [days, setDays] = useState(30)
  const [secret, setSecret] = useState('')
  const [err, setErr] = useState('')
  const run = async (fn: () => Promise<unknown>) => { setErr(''); try { await fn(); list.reload() } catch (e) { setErr((e as Error).message) } }
  const create = () => run(async () => { setSecret((await post<{ key: string }>('/agent-keys', { name: name.trim(), can_act: canAct, days })).key); setName(''); setCanAct(false) })
  return (
    <>
      <h1>AI agents</h1>
      <p>A key lets an AI app on your computer (one that supports MCP) use MediFlow as you, with your permissions and no more.</p>
      <Alert kind="info">
        {patient
          ? 'What the app reads about you and your family is sent to the company that runs it. Create a key only if you accept that.'
          : 'What the agent reads is sent to the company that runs it. Use only an AI app your organisation has approved. Staff tools work only for clinics that have switched AI agents on.'}
      </Alert>
      {(err || list.error) && <Alert kind="error">{err || list.error}</Alert>}
      <form onSubmit={(e) => { e.preventDefault(); create() }} aria-label="New key">
        <label htmlFor="ak-name">Name (which app or computer)</label><br />
        <input id="ak-name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />{' '}
        <label htmlFor="ak-days">Valid for </label>
        <select id="ak-days" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[7, 30, 90].map((d) => <option key={d} value={d}>{d} days</option>)}</select>
        <p><label><input type="checkbox" checked={canAct} onChange={(e) => setCanAct(e.target.checked)} /> Let it prepare actions, such as booking. Each one still needs a yes.</label></p>
        <Button type="submit" disabled={!name.trim()}>Create key</Button>
      </form>
      {secret && (
        <Alert kind="success">
          Copy this key now; it is not shown again.<br />
          <code style={{ wordBreak: 'break-all' }}>{secret}</code><br />
          <Button variant="secondary" onClick={() => setSecret('')}>I have copied it</Button>
        </Alert>
      )}
      <h2>Your keys</h2>
      <Table rows={list.data ?? []} rowKey={(k) => k.id} empty="No keys yet" columns={[
        { header: 'Name', cell: (k) => k.name },
        { header: 'Can', cell: (k) => (k.can_act ? 'Read and act' : 'Read only') },
        { header: 'Expires', cell: (k) => day(k.expires_at) },
        { header: 'Last used', cell: (k) => (k.last_used_at ? day(k.last_used_at) : 'Never') },
        { header: 'Status', cell: (k) => (k.active ? 'Active' : 'Not usable') },
        { header: 'Actions', cell: (k) => (k.active ? <Button variant="secondary" aria-label={`Revoke ${k.name}`} onClick={() => run(() => del(`/agent-keys/${k.id}`))}>Revoke</Button> : null) },
      ]} />
    </>
  )
}
