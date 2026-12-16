import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { InvoiceBody } from '../components/InvoiceBody'
import { ReasonDialog } from '../components/ReasonDialog'
import { Alert, Button, FormField, Loading } from '../components/ui'
import { download, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { METHODS, methodLabel, money, newKey, statusLabel, type Invoice, type Payment } from '../lib/money'
import { useLoad } from '../lib/useLoad'

const when = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
type Run = (fn: () => Promise<unknown>, ok: string) => Promise<void>

/** One invoice for staff: take payment, ask for or decide a refund, cancel, print. */
export function InvoiceView() {
  const { id } = useParams()
  const { can } = useAuth()
  const load = useLoad<Invoice>(`/invoices/${id}`)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const [cancelling, setCancelling] = useState(false)
  const [refund, setRefund] = useState<Payment | null>(null)
  const i = load.data

  const run: Run = async (fn, ok) => {
    setErr(''); setMsg('')
    try { await fn(); setMsg(ok); setRefund(null); setCancelling(false); load.reload() } catch (x) { setErr((x as Error).message); setCancelling(false) }
  }
  const get = (path: string, name: string) => run(() => download(path, name), 'Downloaded.')

  if (load.error) return <Alert kind="error">{load.error}</Alert>
  if (!i) return <Loading />
  return (
    <>
      <p><Link to="/billing">Back to billing</Link></p>
      <h1>Invoice {i.number}</h1>
      {msg && <Alert kind="success">{msg}</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      <p>
        <strong>{i.patient_name}</strong> · {i.clinic_name} · {when(i.issued_at)}
        {i.appointment_reference && <> · Booking {i.appointment_reference}</>} · <strong>{statusLabel(i.status)}</strong>
      </p>
      {i.cancel_reason && <Alert kind="info">Cancelled: {i.cancel_reason}</Alert>}
      {i.discount_reason && <p>Discount reason: {i.discount_reason}</p>}
      <InvoiceBody invoice={i} />
      <p>
        <Button variant="secondary" onClick={() => get(`/invoices/${i.id}/pdf`, `${i.number}.pdf`)}>Download invoice</Button>{' '}
        {can('billing:admin') && i.status !== 'cancelled' && <Button variant="secondary" onClick={() => setCancelling(true)}>Cancel invoice</Button>}
      </p>
      {i.status !== 'cancelled' && Number(i.balance) > 0 && <PayForm key={`${i.id}-${i.payments.length}-${i.balance}`} invoice={i} run={run} />}

      {i.payments.length > 0 && <h2>Payments</h2>}
      <ul>
        {i.payments.map((p) => (
          <li key={p.id} style={{ marginBottom: '.5rem' }}>
            {p.number}: <strong>{money(p.amount)}</strong> by {methodLabel(p.method)}{p.reference && ` (${p.reference})`}, {when(p.received_at)}{' '}
            <Button variant="secondary" onClick={() => get(`/payments/${p.id}/receipt`, `${p.number}.pdf`)}>Receipt</Button>{' '}
            {Number(p.refundable) > 0 && <Button variant="secondary" onClick={() => setRefund(p)}>Refund or reverse</Button>}
          </li>
        ))}
      </ul>
      {refund && <RefundForm key={refund.id} invoice={i} payment={refund} run={run} onClose={() => setRefund(null)} />}

      {i.refunds.length > 0 && <h2>Refunds and reversals</h2>}
      <ul>
        {i.refunds.map((r) => (
          <li key={r.id} style={{ marginBottom: '.5rem' }}>
            {r.kind === 'refund' ? 'Refund' : 'Reversal'} of <strong>{money(r.amount)}</strong>: {r.reason} · <strong>{r.status}</strong>
            {r.decision_note && ` (${r.decision_note})`}
            {r.status === 'requested' && can('billing:admin') && !r.requested_by_me && (
              <>
                {' '}<Button onClick={() => run(() => post(`/refunds/${r.id}/decision`, { approve: true }), 'Approved.')}>Approve</Button>{' '}
                <Button variant="secondary" onClick={() => run(() => post(`/refunds/${r.id}/decision`, { approve: false }), 'Rejected.')}>Reject</Button>
              </>
            )}
            {r.status === 'requested' && (r.requested_by_me || !can('billing:admin')) && <em> · waiting for a clinic admin{r.requested_by_me && ' other than you'}</em>}
          </li>
        ))}
      </ul>
      {cancelling && <ReasonDialog title={`Cancel ${i.number}`} onClose={() => setCancelling(false)} onSubmit={(reason) => run(() => post(`/invoices/${i.id}/cancel`, { reason }), 'Invoice cancelled.')} />}
    </>
  )
}

function PayForm({ invoice, run }: { invoice: Invoice; run: Run }) {
  const [amount, setAmount] = useState(invoice.balance)
  const [method, setMethod] = useState('cash')
  const [reference, setReference] = useState('')
  const [key] = useState(newKey) // the same form sent twice records one payment
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true)
    await run(() => post(`/invoices/${invoice.id}/payments`, { amount, method, reference: reference || null, idempotency_key: key }), 'Payment recorded.')
    setBusy(false)
  }
  return (
    <form onSubmit={submit} className="card" aria-label="Record payment" style={{ marginBottom: '1rem' }}>
      <h2>Record payment</h2>
      <div style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', alignItems: 'end' }}>
        <FormField id="pay-amount" label="Amount" type="number" step="0.01" min="0.01" max={invoice.balance} value={amount} readOnly={!invoice.allow_partial} onChange={(e) => setAmount(e.target.value)} required />
        <div style={{ marginBottom: '1rem' }}><label htmlFor="pay-method">Method</label><br />
          <select id="pay-method" value={method} onChange={(e) => setMethod(e.target.value)}>{METHODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        {method !== 'cash' && <FormField id="pay-ref" label="Transaction reference" value={reference} maxLength={100} onChange={(e) => setReference(e.target.value)} required />}
        <div style={{ marginBottom: '1rem' }}><Button type="submit" disabled={busy}>Record</Button></div>
      </div>
    </form>
  )
}

function RefundForm({ invoice, payment, run, onClose }: { invoice: Invoice; payment: Payment; run: Run; onClose: () => void }) {
  const [amount, setAmount] = useState(payment.refundable)
  const [kind, setKind] = useState('refund')
  const [reason, setReason] = useState('')
  const submit = (e: FormEvent) => {
    e.preventDefault()
    run(() => post(`/invoices/${invoice.id}/refunds`, { payment_id: payment.id, kind, amount, reason }), 'Request sent for approval.')
  }
  return (
    <form onSubmit={submit} className="card" aria-label="Refund request">
      <h2>Refund or reverse {payment.number}</h2>
      <div style={{ marginBottom: '1rem' }}><label htmlFor="rf-kind">What happened?</label><br />
        <select id="rf-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="refund">Money is being returned to the patient</option>
          <option value="reversal">The payment was recorded by mistake (still owed)</option>
        </select></div>
      <FormField id="rf-amount" label="Amount" type="number" step="0.01" min="0.01" max={payment.refundable} value={amount} onChange={(e) => setAmount(e.target.value)} required />
      <FormField id="rf-reason" label="Reason" value={reason} minLength={3} maxLength={300} onChange={(e) => setReason(e.target.value)} required />
      <Button type="submit">Send for approval</Button>{' '}
      <Button variant="secondary" type="button" onClick={onClose}>Close</Button>
    </form>
  )
}
