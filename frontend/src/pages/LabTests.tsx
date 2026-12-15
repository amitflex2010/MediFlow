import { useState } from 'react'
import { Select, type CatalogueTest } from '../components/Reports'
import { Alert, Button, FormField, Loading, Table } from '../components/ui'
import { patch, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useLoad } from '../lib/useLoad'

interface Param { name: string; unit: string; ref_low: string; ref_high: string }
const BLANK: Param = { name: '', unit: '', ref_low: '', ref_high: '' }
const EMPTY = { name: '', category: '', kind: 'lab', sample_type: '', description: '' }

/** Test and diagnostic procedure catalogue: search, add the organisation's own, switch on or off. */
export function LabTests() {
  const { can } = useAuth()
  const [q, setQ] = useState('')
  const list = useLoad<CatalogueTest[]>(`/lab-tests?include_inactive=true&q=${encodeURIComponent(q)}`)
  const [f, setF] = useState(EMPTY)
  const [params, setParams] = useState<Param[]>([BLANK])
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const run = async (fn: () => Promise<unknown>, ok: string) => { setErr(''); setMsg(''); try { await fn(); setMsg(ok); list.reload() } catch (e) { setErr((e as Error).message) } }
  const num = (s: string) => (s.trim() === '' ? null : Number(s))
  const add = () => run(async () => {
    await post('/lab-tests', {
      name: f.name.trim(), category: f.category.trim(), kind: f.kind, sample_type: f.sample_type.trim() || null, description: f.description.trim() || null,
      parameters: params.filter((p) => p.name.trim()).map((p) => ({ name: p.name.trim(), unit: p.unit.trim() || null, ref_low: num(p.ref_low), ref_high: num(p.ref_high) })),
    })
    setF(EMPTY); setParams([BLANK])
  }, 'Test added.')
  // clinic administrators manage their own entries; the platform administrator manages the platform list
  const editable = (t: CatalogueTest) => (can('clinic:manage') ? t.scope === 'clinic' : t.scope === 'platform')
  const set = (i: number, k: keyof Param, v: string) => setParams(params.map((p, j) => (j === i ? { ...p, [k]: v } : p)))
  return (
    <>
      <h1>Lab tests and procedures</h1>
      <p>Platform entries carry no reference ranges, because ranges differ between laboratories. Add your own entry with the ranges your lab uses.</p>
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || list.error) && <Alert kind="error">{err || list.error}</Alert>}
      <FormField id="lt-q" label="Search by name or category" value={q} onChange={(e) => setQ(e.target.value)} />
      {list.loading && !list.data ? <Loading /> : (
        <Table rows={list.data ?? []} rowKey={(t) => t.id} empty="No tests found" columns={[
          { header: 'Name', cell: (t) => t.name },
          { header: 'Category', cell: (t) => `${t.category}${t.kind === 'diagnostic' ? ' (procedure)' : ''}` },
          { header: 'Sample', cell: (t) => t.sample_type ?? '—' },
          { header: 'Values', cell: (t) => t.parameters.map((p) => `${p.name}${p.unit ? ` (${p.unit})` : ''}`).join(', ') || '—' },
          { header: 'Source', cell: (t) => (t.scope === 'platform' ? 'Platform list' : 'This organisation') },
          { header: 'Status', cell: (t) => (t.active ? 'Active' : 'Inactive') },
          { header: 'Actions', cell: (t) => (editable(t) ? <Button variant="secondary" onClick={() => run(() => patch(`/lab-tests/${t.id}`, { active: !t.active }), t.active ? 'Test deactivated.' : 'Test activated.')}>{t.active ? 'Deactivate' : 'Activate'}</Button> : null) },
        ]} />
      )}
      <section aria-label="Add test">
        <h2>Add a test or procedure</h2>
        <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap', alignItems: 'end' }}>
          <FormField id="lt-name" label="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <FormField id="lt-cat" label="Category" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} />
          <Select id="lt-kind" label="Kind" value={f.kind} onChange={(v) => setF({ ...f, kind: v })}><option value="lab">Lab test</option><option value="diagnostic">Diagnostic procedure</option></Select>
          <FormField id="lt-sample" label="Sample type" value={f.sample_type} onChange={(e) => setF({ ...f, sample_type: e.target.value })} />
          <FormField id="lt-desc" label="Description" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
        </div>
        <h3>Values measured (optional)</h3>
        {params.map((p, i) => (
          <div key={i} style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap' }}>
            <FormField id={`p-${i}-name`} label="Value name" value={p.name} onChange={(e) => set(i, 'name', e.target.value)} />
            <FormField id={`p-${i}-unit`} label="Unit" value={p.unit} onChange={(e) => set(i, 'unit', e.target.value)} />
            <FormField id={`p-${i}-low`} label="Range low" type="number" step="any" value={p.ref_low} onChange={(e) => set(i, 'ref_low', e.target.value)} />
            <FormField id={`p-${i}-high`} label="Range high" type="number" step="any" value={p.ref_high} onChange={(e) => set(i, 'ref_high', e.target.value)} />
          </div>
        ))}
        <p>
          <Button variant="secondary" onClick={() => setParams([...params, BLANK])}>Add value</Button>{' '}
          <Button disabled={f.name.trim().length < 2 || f.category.trim().length < 2} onClick={add}>Add test</Button>
        </p>
      </section>
    </>
  )
}
