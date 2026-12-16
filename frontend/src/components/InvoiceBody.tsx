import { money, type Invoice } from '../lib/money'
import { Table } from './ui'

/** The lines and totals of one invoice, for staff and patient alike. */
export function InvoiceBody({ invoice: i }: { invoice: Invoice }) {
  const rows = i.lines.map((l, k) => ({ ...l, key: String(k) }))
  return (
    <>
      <Table rows={rows} rowKey={(l) => l.key} columns={[
        { header: 'Item', cell: (l) => l.description },
        { header: 'Qty', cell: (l) => l.quantity },
        { header: 'Price', cell: (l) => money(l.unit_price) },
        { header: 'Discount', cell: (l) => (Number(l.discount) ? money(l.discount) : '—') },
        { header: 'Tax', cell: (l) => (Number(l.tax) ? `${money(l.tax)} (${Number(l.tax_rate)}%)` : '—') },
        { header: 'Amount', cell: (l) => money(l.amount) },
      ]} />
      <p>
        Total <strong>{money(i.total)}</strong> · Paid {money(i.paid)}
        {Number(i.refunded) > 0 && <> · Refunded {money(i.refunded)}</>}
        {' '}· To pay <strong>{money(i.balance)}</strong>
      </p>
    </>
  )
}
