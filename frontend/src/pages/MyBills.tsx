import { useState } from 'react'
import { InvoiceBody } from '../components/InvoiceBody'
import { PageHead } from '../components/portal'
import { ProfileSelect, type Profile } from '../components/ProfileSelect'
import { Alert, Button, EmptyState, Loading } from '../components/ui'
import { download } from '../lib/api'
import { money, statusLabel, type Invoice } from '../lib/money'
import { useLoad } from '../lib/useLoad'

/** The patient's bills and receipts, per family member. Payment is made at the clinic. */
export function MyBills() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [pick, setPick] = useState('')
  const pid = pick || profiles.data?.[0]?.id || ''
  return (
    <>
      <PageHead icon="bill" title="My bills" lead="Pay at the clinic. Receipts appear here once the clinic records your payment." />
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <ProfileSelect profiles={profiles.data ?? []} value={pid} onChange={setPick} />
          {pid && <List key={pid} pid={pid} />}
        </>
      )}
    </>
  )
}

function List({ pid }: { pid: string }) {
  const list = useLoad<Invoice[]>(`/me/patients/${pid}/invoices`)
  const [err, setErr] = useState('')
  const get = (path: string, name: string) => download(path, name).catch((e: Error) => setErr(e.message))
  if (list.error) return <Alert kind="error">{list.error}</Alert>
  if (!list.data) return <Loading />
  if (list.data.length === 0) return <EmptyState title="No bills yet" />
  return (
    <>
      {err && <Alert kind="error">{err}</Alert>}
      {list.data.map((i) => (
        <section key={i.id} className="card" aria-label={`Invoice ${i.number}`} style={{ marginBottom: '1rem' }}>
          <header className="card-head">
            <h2>{i.number}</h2>
            <span className={`pill ${Number(i.balance) > 0 ? 'warn' : i.status === 'paid' ? 'good' : ''}`}>{statusLabel(i.status)}</span>
          </header>
          <p>{i.clinic_name} · {new Date(i.issued_at).toLocaleDateString([], { dateStyle: 'medium' })}{Number(i.balance) > 0 && <> · <strong>{money(i.balance)} to pay</strong></>}</p>
          <details>
            <summary>Details</summary>
            <InvoiceBody invoice={i} />
          </details>
          <p>
            <Button variant="secondary" onClick={() => get(`/me/invoices/${i.id}/pdf`, `${i.number}.pdf`)}>Download invoice</Button>{' '}
            {i.payments.map((p) => <Button key={p.id} variant="secondary" onClick={() => get(`/me/payments/${p.id}/receipt`, `${p.number}.pdf`)}>Receipt {money(p.amount)}</Button>)}
          </p>
        </section>
      ))}
    </>
  )
}
