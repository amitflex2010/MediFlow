import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ReasonDialog } from '../components/ReasonDialog'
import { ReportCard, ReportUpload, Select, type CatalogueTest, type Report } from '../components/Reports'
import { Alert, Button, FormField, Table } from '../components/ui'
import { api, post } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Order {
  id: string; reference: string; status: string; clinic_name: string; doctor_name: string; created_at: string; report_count: number
  items: { name: string }[]; notes: string | null; external_provider: string | null; external_reference: string | null; cancel_reason: string | null; next_statuses: string[]
}
interface Consult { id: string }

const day = (iso: string) => new Date(iso).toLocaleDateString([], { dateStyle: 'medium' })

/** Tests and reports for one appointment: order, track, upload, record values and review. */
export function Labs() {
  const { id } = useParams()
  const orders = useLoad<Order[]>(`/appointments/${id}/lab-orders`)
  const reports = useLoad<Report[]>(`/appointments/${id}/reports`)
  const consult = useLoad<Consult>(`/appointments/${id}/consultation`)
  const [err, setErr] = useState('')
  const [cancelling, setCancelling] = useState<Order | null>(null)
  const [source, setSource] = useState('external_lab')
  const [orderId, setOrderId] = useState('')
  const reload = () => { orders.reload(); reports.reload() }
  const move = async (o: Order, status: string, note?: string) => { setErr(''); try { await post(`/lab-orders/${o.id}/status`, { status, note }); orders.reload() } catch (e) { setErr((e as Error).message) } }
  return (
    <>
      <p><Link to="/workspace">← My day</Link> · <Link to={`/workspace/${id}`}>Patient chart</Link> · <Link to={`/workspace/${id}/consult`}>Consultation</Link></p>
      <h1>Tests and reports</h1>
      {(err || orders.error || reports.error) && <Alert kind="error">{err || orders.error || reports.error}</Alert>}
      <NewOrder id={id!} onDone={orders.reload} />
      <h2>Lab orders</h2>
      <Table rows={orders.data ?? []} rowKey={(o) => o.id} empty="No tests ordered" columns={[
        { header: 'Ordered', cell: (o) => <>{day(o.created_at)}<br /><small>{o.reference}</small></> },
        { header: 'Tests', cell: (o) => <>{o.items.map((i) => i.name).join(', ')}{o.notes && <><br /><small>{o.notes}</small></>}</> },
        { header: 'Lab', cell: (o) => [o.external_provider, o.external_reference].filter(Boolean).join(' · ') || '—' },
        { header: 'Doctor / clinic', cell: (o) => `${o.doctor_name}, ${o.clinic_name}` },
        { header: 'Status', cell: (o) => <>{o.status}{o.cancel_reason ? ` (${o.cancel_reason})` : ''}{o.report_count > 0 && <><br /><small>{o.report_count} report(s)</small></>}</> },
        { header: 'Actions', cell: (o) => <>{o.next_statuses.map((s) => <Button key={s} variant="secondary" onClick={() => (s === 'cancelled' ? setCancelling(o) : move(o, s))}>{s === 'cancelled' ? 'Cancel' : `Mark ${s}`}</Button>)}</> },
      ]} />
      {cancelling && <ReasonDialog title={`Cancel ${cancelling.reference}`} onClose={() => setCancelling(null)} onSubmit={(reason) => { const o = cancelling; setCancelling(null); move(o, 'cancelled', reason) }} />}
      <h2>Upload a report</h2>
      <ReportUpload path={`/appointments/${id}/reports`} idPrefix="up" extra={{ source, order_id: orderId }} onDone={reload} choices={(
        <>
          <Select id="up-source" label="Source" value={source} onChange={setSource}><option value="external_lab">External lab</option><option value="clinic">This clinic</option></Select>
          <Select id="up-order" label="For order" value={orderId} onChange={setOrderId}>
            <option value="">No order (outside report)</option>
            {orders.data?.filter((o) => o.status !== 'cancelled').map((o) => <option key={o.id} value={o.id}>{o.reference}</option>)}
          </Select>
        </>
      )} />
      <h2>Reports</h2>
      {reports.data?.length === 0 && <p>No reports on record.</p>}
      {reports.data?.map((r) => <ReportCard key={r.id} report={r} doctor followUp={consult.data?.id} onChange={reload} />)}
    </>
  )
}

function NewOrder({ id, onDone }: { id: string; onDone: () => void }) {
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<CatalogueTest[]>([])
  const [picked, setPicked] = useState<CatalogueTest[]>([])
  const [custom, setCustom] = useState<string[]>([])
  const [notes, setNotes] = useState('')
  const [provider, setProvider] = useState('')
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return }
    const t = setTimeout(() => { api<CatalogueTest[]>(`/lab-tests?q=${encodeURIComponent(q.trim())}`).then(setHits).catch(() => setHits([])) }, 250)
    return () => clearTimeout(t)
  }, [q])
  const submit = async () => {
    setErr(''); setMsg('')
    try {
      const o = await post<Order>(`/appointments/${id}/lab-orders`, { test_ids: picked.map((t) => t.id), custom: custom.map((name) => ({ name })), notes: notes.trim() || null, external_provider: provider.trim() || null })
      setPicked([]); setCustom([]); setNotes(''); setProvider(''); setQ(''); setMsg(`Order ${o.reference} created.`); onDone()
    } catch (e) { setErr((e as Error).message) }
  }
  return (
    <section aria-label="New order">
      <h2>Order tests</h2>
      {msg && <Alert kind="success">{msg}</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      <FormField id="t-search" label="Search tests" value={q} onChange={(e) => setQ(e.target.value)} />
      <ul aria-label="Search results">{hits.map((t) => <li key={t.id}><Button variant="secondary" onClick={() => { if (!picked.some((p) => p.id === t.id)) setPicked([...picked, t]); setQ('') }}>{t.name} — {t.category}</Button></li>)}</ul>
      {q.trim().length >= 2 && <Button variant="secondary" onClick={() => { setCustom([...custom, q.trim()]); setQ('') }}>Add “{q.trim()}” as written</Button>}
      <ul aria-label="Selected tests">
        {picked.map((t) => <li key={t.id}>{t.name} <Button variant="secondary" onClick={() => setPicked(picked.filter((p) => p.id !== t.id))}>Remove</Button></li>)}
        {custom.map((name, i) => <li key={`${name}-${i}`}>{name} <Button variant="secondary" onClick={() => setCustom(custom.filter((_, j) => j !== i))}>Remove</Button></li>)}
      </ul>
      <FormField id="t-notes" label="Instructions (optional)" maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} />
      <FormField id="t-lab" label="External lab (optional)" maxLength={200} value={provider} onChange={(e) => setProvider(e.target.value)} />
      <Button disabled={!picked.length && !custom.length} onClick={submit}>Order tests</Button>
    </section>
  )
}
