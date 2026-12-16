import { useEffect, useState } from 'react'
import { download } from '../lib/api'
import { AMBER, BLUE, GREEN, RED, seriesFrom, type Cell } from '../lib/chartData'
import { useLoad } from '../lib/useLoad'
import { Bars, Columns, Donut } from './Charts'
import { Icon, type IconName } from './icons'
import { Card } from './portal'
import { Alert, Button, FormField, Loading, Table } from './ui'

interface Data { date_from: string; date_to: string; stats: { label: string; value: string; how: string }[]; tables: { title: string; columns: string[]; rows: Cell[][]; chart: number | null }[] }

const shown = (v: Cell, column: string) => (typeof v === 'number' && column.includes('₹') ? v.toLocaleString('en-IN', { minimumFractionDigits: 2 }) : (v ?? '—'))

/** A picture for each headline figure, chosen by the words in its name. */
const PICTURES: [RegExp, IconName][] = [[/new patient/i, 'add'], [/patient/i, 'people'], [/cancel|returned|refund|reversal/i, 'undo'], [/no-show/i, 'x'], [/wait|owed/i, 'clock'], [/consultation/i, 'doctor'], [/follow/i, 'check'], [/received|collected|billed|discount/i, 'bill'], [/appointment/i, 'calendar']]
const picture = (label: string): IconName => PICTURES.find(([words]) => words.test(label))?.[1] ?? 'chart'
const SHARES = [BLUE, AMBER, GREEN, RED, '#7a5ccc']

type Block = Data['tables'][number]
const numberColumn = (t: Block) => t.columns.findIndex((c, i) => i > 0 && (c === 'Appointments' || c.includes('₹')))

/** The chart that suits a table: columns over time, shares of payment methods, or bars by name. */
function Chart({ t }: { t: Block }) {
  const labels = t.rows.map((r) => String(r[0]))
  if (t.chart !== null) return <Columns name={t.title} labels={labels} parts={seriesFrom(t.columns, t.rows, t.chart)} />
  const value = numberColumn(t)
  if (t.columns[0] === 'Method') return <Donut caption="received" money slices={t.rows.map((r, i) => ({ name: String(r[0]), colour: SHARES[i % SHARES.length], value: Number(r[value]) }))} />
  return <Bars labels={labels} parts={seriesFrom(t.columns, t.rows, value)} money={t.columns[value].includes('₹')} />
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
  // a folded table is not printed, so open them for the print and fold them again after
  useEffect(() => {
    const opened: HTMLDetailsElement[] = []
    const open = () => document.querySelectorAll<HTMLDetailsElement>('.charts details:not([open])').forEach((x) => { x.open = true; opened.push(x) })
    const fold = () => opened.splice(0).forEach((x) => { x.open = false })
    window.addEventListener('beforeprint', open)
    window.addEventListener('afterprint', fold)
    return () => { window.removeEventListener('beforeprint', open); window.removeEventListener('afterprint', fold) }
  }, [])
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
          <p className="muted">{d.date_from} to {d.date_to}</p>
          <div className="kpis">
            {d.stats.map((s) => (
              <div key={s.label} className="card kpi">
                <span className="tile small" aria-hidden="true"><Icon name={picture(s.label)} /></span>
                <div className="kpi-label">{s.label}</div>
                <div className="kpi-value">{s.value}</div>
                <small>{s.how}</small>
              </div>
            ))}
          </div>
          <div className="charts">
            {d.tables.map((t) => {
              const rows = t.rows.map((cells, i) => ({ cells, id: String(i) }))
              const table = <Table rows={rows} rowKey={(r) => r.id} empty="Nothing in this range" columns={t.columns.map((c, i) => ({ header: c, cell: (r: { cells: Cell[] }) => shown(r.cells[i], c) }))} />
              const drawn = t.rows.length > 0 && (t.chart !== null || numberColumn(t) >= 0)
              const parts = t.chart !== null && t.columns.includes('Completed') ? seriesFrom(t.columns, t.rows, t.chart) : null
              return [
                <div key={t.title} className={t.chart !== null ? (parts ? 'chart-wide' : 'chart-full') : drawn ? '' : 'chart-full'}>
                  <Card title={t.title} icon={t.columns[0] === 'Method' ? 'bill' : t.chart !== null ? 'chart' : 'people'}>
                    {drawn ? <><Chart t={t} /><details><summary>Table</summary>{table}</details></> : table}
                  </Card>
                </div>,
                parts && (
                  <div key={`${t.title}-shares`} className="chart-side">
                    <Card title="By status" icon="check">
                      <Donut caption="appointments" slices={parts.map((s) => ({ name: s.name, colour: s.colour, value: s.values.reduce((a, b) => a + b, 0) }))} />
                    </Card>
                  </div>
                ),
              ]
            })}
          </div>
        </>
      )}
    </>
  )
}
