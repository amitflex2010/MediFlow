import { useState } from 'react'
import { download } from '../lib/api'
import { useLoad } from '../lib/useLoad'
import { Alert, Button, FormField, Loading, Table } from './ui'

type Cell = string | number | null
interface Data { date_from: string; date_to: string; stats: { label: string; value: string; how: string }[]; tables: { title: string; columns: string[]; rows: Cell[][]; chart: number | null }[] }

const BLUE = '#257de0'
const shown = (v: Cell, column: string) => (typeof v === 'number' && column.includes('₹') ? v.toLocaleString('en-IN', { minimumFractionDigits: 2 }) : (v ?? '—'))

/** One series as bars from zero; the table under it is the text alternative. */
function Bars({ labels, values, name }: { labels: string[]; values: number[]; name: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const W = 720, H = 180, LEFT = 56, TOP = 8, BOTTOM = 22
  const top = Math.max(0, ...values), bottom = Math.min(0, ...values)
  const span = top - bottom || 1
  const y = (v: number) => TOP + ((top - v) / span) * (H - TOP - BOTTOM)
  const step = (W - LEFT) / values.length
  const width = Math.max(1, Math.min(32, step - 2))
  const fmt = (v: number) => v.toLocaleString('en-IN', { maximumFractionDigits: 2 })
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: 'auto' }} role="img" aria-label={`${name} from ${labels[0]} to ${labels[labels.length - 1]}. The table below lists the values.`}>
        {[top, bottom].filter((v, i) => i === 0 || v < 0).map((v) => <text key={v} x={LEFT - 6} y={y(v) + 4} textAnchor="end" fontSize="12" fill="#5b6776">{fmt(v)}</text>)}
        {values.map((v, i) => {
          const x = LEFT + i * step + (step - width) / 2
          const h = Math.abs(y(v) - y(0)), r = Math.min(4, h, width / 2)
          const end = v >= 0 ? y(0) - h : y(0) + h, dir = v >= 0 ? 1 : -1
          return (
            <g key={labels[i]}>
              {h > 0 && <path fill={BLUE} opacity={hover === null || hover === i ? 1 : 0.55} d={`M${x},${y(0)}V${end + dir * r}Q${x},${end} ${x + r},${end}H${x + width - r}Q${x + width},${end} ${x + width},${end + dir * r}V${y(0)}Z`} />}
              <rect x={LEFT + i * step} y={TOP} width={step} height={H - TOP - BOTTOM} fill="transparent" onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onClick={() => setHover(i)} />
            </g>
          )
        })}
        <line x1={LEFT} x2={W} y1={y(0)} y2={y(0)} stroke="#9aa4b2" />
        <text x={LEFT} y={H - 6} fontSize="12" fill="#5b6776">{labels[0]}</text>
        {labels.length > 1 && <text x={W} y={H - 6} textAnchor="end" fontSize="12" fill="#5b6776">{labels[labels.length - 1]}</text>}
        {top === 0 && bottom === 0 && <text x={(W + LEFT) / 2} y={H / 2} textAnchor="middle" fontSize="13" fill="#5b6776">Nothing in this range</text>}
      </svg>
      <p aria-live="polite" style={{ margin: 0, minHeight: '1.4em' }}>{hover !== null && <><strong>{fmt(values[hover])}</strong> · {labels[hover]}</>}</p>
    </>
  )
}

/** Date filters, headline figures with their rules, charts, tables and CSV export for one report. */
export function AnalyticsReport({ path, params, csvName }: { path: string; params: Record<string, string>; csvName: string }) {
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [group, setGroup] = useState('day')
  const [err, setErr] = useState('')
  const query = new URLSearchParams({ ...params, group, ...(from && { date_from: from }), ...(to && { date_to: to }) })
  const report = useLoad<Data>(`${path}?${query}`)
  const d = report.data
  return (
    <>
      <div className="no-print" style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', alignItems: 'end' }}>
        <FormField id="an-from" label="From" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        <FormField id="an-to" label="To" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        <div style={{ marginBottom: '1rem' }}><label htmlFor="an-group">Group by</label><br />
          <select id="an-group" value={group} onChange={(e) => setGroup(e.target.value)}><option value="day">Day</option><option value="week">Week</option><option value="month">Month</option></select></div>
        <div style={{ marginBottom: '1rem' }}>
          <Button variant="secondary" onClick={() => download(`${path}/export?${query}`, `${csvName}.csv`).catch((e: Error) => setErr(e.message))}>Download CSV</Button>{' '}
          <Button variant="secondary" onClick={() => window.print()}>Print or save as PDF</Button>
        </div>
      </div>
      {(err || report.error) && <Alert kind="error">{err || report.error}</Alert>}
      {report.loading && !d && <Loading />}
      {d && !report.error && (
        <>
          <p>{d.date_from} to {d.date_to}</p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: '.75rem' }}>
            {d.stats.map((s) => (
              <div key={s.label} className="card">
                <div>{s.label}</div>
                <div style={{ fontSize: '1.5rem', fontWeight: 600 }}>{s.value}</div>
                <small>{s.how}</small>
              </div>
            ))}
          </div>
          {d.tables.map((t) => {
            const rows = t.rows.map((cells, i) => ({ cells, id: String(i) }))
            const table = <Table rows={rows} rowKey={(r) => r.id} empty="Nothing in this range" columns={t.columns.map((c, i) => ({ header: c, cell: (r: { cells: Cell[] }) => shown(r.cells[i], c) }))} />
            return (
              <section key={t.title} aria-label={t.title}>
                <h2>{t.title}</h2>
                {t.chart === null || t.rows.length === 0 ? table : (
                  <>
                    <Bars name={t.columns[t.chart]} labels={t.rows.map((r) => String(r[0]))} values={t.rows.map((r) => Number(r[t.chart as number]))} />
                    <details><summary>Table</summary>{table}</details>
                  </>
                )}
              </section>
            )
          })}
        </>
      )}
    </>
  )
}
