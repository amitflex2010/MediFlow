import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useClinic } from '../components/ClinicSelect'
import { Alert, Button, FormField, Loading, Table } from '../components/ui'
import { useAuth } from '../lib/auth'
import { methodLabel, money, statusLabel, type InvoiceSummary } from '../lib/money'
import { useLoad } from '../lib/useLoad'

interface Day { methods: { method: string; received: string; returned: string }[]; received: string; returned: string; net: string; outstanding: string }

/** Reception's billing view: what is owed, what was paid, and what came in on a day. */
export function Billing() {
  const { can } = useAuth()
  const { clinicId, select, error } = useClinic()
  const [status, setStatus] = useState('pending')
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [day, setDay] = useState('')
  const query = new URLSearchParams({ clinic_id: clinicId, ...(status && { status }), ...(q && { q }) })
  const list = useLoad<InvoiceSummary[]>(`/invoices?${query}`, !!clinicId)
  const summary = useLoad<Day>(`/billing/summary?${new URLSearchParams({ clinic_id: clinicId, ...(day && { on: day }) })}`, !!clinicId)
  const search = (e: FormEvent) => { e.preventDefault(); setQ(text.trim()); if (text.trim()) setStatus('') }

  return (
    <>
      <h1>Billing</h1>
      <p>
        <Link to="/billing/new">New invoice</Link>
        {can('billing:admin') && <> · <Link to="/billing/setup">Price list and settings</Link></>}
      </p>
      {(error || list.error || summary.error) && <Alert kind="error">{error || list.error || summary.error}</Alert>}
      {select}

      <section className="card" aria-label="Collections" style={{ margin: '1rem 0' }}>
        <h2>Collections</h2>
        <FormField id="bill-day" label="Day (today if empty)" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
        {summary.data && (
          <>
            <p>Received <strong>{money(summary.data.received)}</strong> · Returned {money(summary.data.returned)} · Net <strong>{money(summary.data.net)}</strong></p>
            {summary.data.methods.length > 0 && <ul>{summary.data.methods.map((m) => <li key={m.method}>{methodLabel(m.method)}: {money(m.received)}{Number(m.returned) > 0 && `, returned ${money(m.returned)}`}</li>)}</ul>}
            <p>Still owed on all invoices: {money(summary.data.outstanding)}</p>
          </>
        )}
      </section>

      <form onSubmit={search} style={{ display: 'flex', gap: '.75rem', alignItems: 'end', flexWrap: 'wrap', marginBottom: '1rem' }}>
        <div style={{ marginBottom: '1rem' }}><label htmlFor="bill-status">Show</label><br />
          <select id="bill-status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="pending">Waiting for payment</option>
            <option value="paid">Paid</option>
            <option value="refund_waiting">Refund waiting for approval</option>
            <option value="cancelled">Cancelled</option>
            <option value="">All</option>
          </select></div>
        <FormField id="bill-q" label="Patient, invoice or booking reference" value={text} onChange={(e) => setText(e.target.value)} />
        <div style={{ marginBottom: '1rem' }}><Button type="submit">Search</Button></div>
      </form>
      {list.loading && !list.data ? <Loading /> : (
        <Table rows={list.data ?? []} rowKey={(i) => i.id} empty="No invoices here" columns={[
          { header: 'Invoice', cell: (i) => <Link to={`/billing/invoices/${i.id}`}>{i.number}</Link> },
          { header: 'Date', cell: (i) => new Date(i.issued_at).toLocaleDateString([], { dateStyle: 'medium' }) },
          { header: 'Patient', cell: (i) => i.patient_name },
          { header: 'Total', cell: (i) => money(i.total) },
          { header: 'To pay', cell: (i) => money(i.balance) },
          { header: 'Status', cell: (i) => <>{statusLabel(i.status)}{i.refund_waiting && <strong> · refund waiting</strong>}</> },
        ]} />
      )}
    </>
  )
}
