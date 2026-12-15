import { useState } from 'react'
import { Alert, Button, FormField, Loading, Table } from '../components/ui'
import { patch, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useLoad } from '../lib/useLoad'

interface Medicine { id: string; display: string; generic_name: string; brand_name: string | null; strength: string | null; dosage_form: string | null; route: string | null; active: boolean; scope: 'platform' | 'clinic' }

/** Medicine catalogue: search, add the clinic's own entries, switch entries on or off. */
export function Medicines() {
  const { can } = useAuth()
  const [q, setQ] = useState('')
  const list = useLoad<Medicine[]>(`/medicines?include_inactive=true&q=${encodeURIComponent(q)}`)
  const [f, setF] = useState({ generic_name: '', brand_name: '', strength: '', dosage_form: '', route: '' })
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const manage = can('medicine:manage')
  const run = async (fn: () => Promise<unknown>, ok: string) => { setErr(''); setMsg(''); try { await fn(); setMsg(ok); list.reload() } catch (e) { setErr((e as Error).message) } }
  const add = () => run(async () => { await post('/medicines', Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v.trim() || null]))); setF({ generic_name: '', brand_name: '', strength: '', dosage_form: '', route: '' }) }, 'Medicine added.')
  return (
    <>
      <h1>Medicine catalogue</h1>
      <p>A search aid for prescribers. Being listed is not a recommendation to prescribe, and doctors can always write a medicine that is not listed.</p>
      {msg && <Alert kind="success">{msg}</Alert>}
      {(err || list.error) && <Alert kind="error">{err || list.error}</Alert>}
      <FormField id="med-q" label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
      {list.loading && !list.data ? <Loading /> : (
        <Table rows={list.data ?? []} rowKey={(m) => m.id} empty="No medicines found" columns={[
          { header: 'Medicine', cell: (m) => m.display }, { header: 'Route', cell: (m) => m.route ?? '—' },
          { header: 'Source', cell: (m) => (m.scope === 'platform' ? 'Platform list' : 'This organisation') },
          { header: 'Status', cell: (m) => (m.active ? 'Active' : 'Inactive') },
          { header: 'Actions', cell: (m) => (manage && (m.scope === 'clinic' || !can('clinic:manage')) ? <Button variant="secondary" onClick={() => run(() => patch(`/medicines/${m.id}`, { active: !m.active }), m.active ? 'Medicine deactivated.' : 'Medicine activated.')}>{m.active ? 'Deactivate' : 'Activate'}</Button> : null) },
        ]} />
      )}
      {manage && can('clinic:manage') && (
        <section aria-label="Add medicine"><h2>Add a medicine for this organisation</h2>
          <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap' }}>
            <FormField id="a-generic" label="Generic name" value={f.generic_name} onChange={(e) => setF({ ...f, generic_name: e.target.value })} />
            <FormField id="a-brand" label="Brand name" value={f.brand_name} onChange={(e) => setF({ ...f, brand_name: e.target.value })} />
            <FormField id="a-strength" label="Strength" value={f.strength} onChange={(e) => setF({ ...f, strength: e.target.value })} />
            <FormField id="a-form" label="Dosage form" value={f.dosage_form} onChange={(e) => setF({ ...f, dosage_form: e.target.value })} />
            <FormField id="a-route" label="Route" value={f.route} onChange={(e) => setF({ ...f, route: e.target.value })} />
          </div>
          <Button disabled={f.generic_name.trim().length < 2} onClick={add}>Add medicine</Button>
        </section>
      )}
    </>
  )
}
