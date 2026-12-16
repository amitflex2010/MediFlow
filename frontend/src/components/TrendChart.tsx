import { useState } from 'react'
import { Table } from './ui'

export interface Point { at: string; value: number; value2: number | null; source: string; ref_low: number | null; ref_high: number | null; flags?: string[] }
export interface Series { key: string; label: string; unit: string | null; points: Point[] }

const W = 360, H = 180, LEFT = 40, RIGHT = 12, TOP = 10, BOTTOM = 26
const BLUE = '#257de0', ORANGE = '#f47230' // checked for colour-blind separation; the table is the text alternative
const day = (iso: string) => new Date(iso).toLocaleDateString([], { dateStyle: 'medium' })
const printed = (p: Point) => (p.ref_low != null && p.ref_high != null ? `${p.ref_low} – ${p.ref_high}` : p.ref_low != null ? `≥ ${p.ref_low}` : p.ref_high != null ? `≤ ${p.ref_high}` : '—')

/** One measure over time, with a table of the same readings. No reading is judged. */
export function TrendChart({ series }: { series: Series }) {
  const [hover, setHover] = useState<number | null>(null)
  const { points, unit, label } = series
  const pressure = points.some((p) => p.value2 != null)
  const title = `${label}${unit ? ` (${unit})` : ''}`
  if (points.length === 0) {
    return <section className="card" aria-label={title}><h2>{title}</h2><p>No readings in this period.</p></section>
  }
  const times = points.map((p) => new Date(p.at).getTime())
  const values = points.flatMap((p) => (p.value2 == null ? [p.value] : [p.value, p.value2]))
  const min = Math.min(...values), max = Math.max(...values)
  const pad = (max - min) * 0.1 || Math.abs(max) * 0.05 || 1
  const lo = min - pad, hi = max + pad
  const first = times[0], last = times[times.length - 1]
  const x = (t: number) => (first === last ? (LEFT + W - RIGHT) / 2 : LEFT + ((t - first) / (last - first)) * (W - LEFT - RIGHT))
  const y = (v: number) => TOP + (1 - (v - lo) / (hi - lo)) * (H - TOP - BOTTOM)
  const line = (get: (p: Point) => number) => points.map((p, i) => `${x(times[i])},${y(get(p))}`).join(' ')
  const lines: [string, (p: Point) => number, string][] = pressure
    ? [['Systolic', (p) => p.value, BLUE], ['Diastolic', (p) => p.value2 as number, ORANGE]]
    : [[label, (p) => p.value, BLUE]]
  const text = (p: Point) => `${p.value2 == null ? p.value : `${p.value}/${p.value2}`}${unit ? ` ${unit}` : ''}`
  const shown = points[hover ?? points.length - 1]
  const flagged = points.some((p) => p.flags?.length)
  const apart = points.length > 1 ? Math.round((last - first) / 86_400_000 / (points.length - 1)) : 0
  const rows = points.map((p, i) => ({ ...p, id: `${p.at}-${i}` })).reverse()
  return (
    <section className="card" aria-label={title}>
      <h2>{title}</h2>
      {pressure && <p style={{ margin: 0 }}>{lines.map(([name, , colour]) => <span key={name} style={{ marginRight: '1rem' }}><span aria-hidden style={{ display: 'inline-block', width: 12, height: 3, background: colour, verticalAlign: 'middle', marginRight: 4 }} />{name}</span>)}</p>}
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: 'auto' }} role="img" aria-label={`${title}: ${points.length} reading(s) from ${day(points[0].at)} to ${day(points[points.length - 1].at)}. The table below lists them.`}>
        {[lo + pad, (lo + hi) / 2, hi - pad].map((v, i) => (
          <g key={i}>
            <line x1={LEFT} x2={W - RIGHT} y1={y(v)} y2={y(v)} stroke="#e3e7ed" />
            <text x={LEFT - 6} y={y(v) + 4} textAnchor="end" fontSize="12" fill="#5b6776">{Math.round(v * 10) / 10}</text>
          </g>
        ))}
        <text x={LEFT} y={H - 8} fontSize="12" fill="#5b6776">{day(points[0].at)}</text>
        {first !== last && <text x={W - RIGHT} y={H - 8} textAnchor="end" fontSize="12" fill="#5b6776">{day(points[points.length - 1].at)}</text>}
        {hover != null && <line x1={x(times[hover])} x2={x(times[hover])} y1={TOP} y2={H - BOTTOM} stroke="#9aa4b2" />}
        {lines.map(([name, get, colour]) => (
          <g key={name}>
            {points.length > 1 && <polyline points={line(get)} fill="none" stroke={colour} strokeWidth="2" strokeLinejoin="round" />}
            {points.map((p, i) => <circle key={i} cx={x(times[i])} cy={y(get(p))} r="4" fill={colour} stroke="#fff" strokeWidth="2" />)}
            {points.map((p, i) => !!p.flags?.some((f) => !pressure || f.startsWith(name.toLowerCase())) && <rect key={`f${i}`} x={x(times[i]) - 7} y={y(get(p)) - 7} width="14" height="14" fill="none" stroke="#1f2933" strokeWidth="1.5" />)}
          </g>
        ))}
        {points.map((p, i) => <rect key={i} x={x(times[i]) - 12} y={TOP} width="24" height={H - TOP - BOTTOM} fill="transparent" tabIndex={0} aria-label={`${day(p.at)}: ${text(p)}${p.flags?.length ? `, ${p.flags.join('; ')}` : ''}`} onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onClick={() => setHover(i)} onMouseLeave={() => setHover(null)} onBlur={() => setHover(null)} />)}
      </svg>
      <p aria-live="polite" style={{ margin: '.25rem 0' }}>{hover == null ? 'Latest: ' : ''}<strong>{text(shown)}</strong> · {day(shown.at)}<br /><small>{shown.source}</small>{!!shown.flags?.length && <><br /><strong>□ For review: </strong>{shown.flags.join('; ')}</>}</p>
      <p style={{ margin: '.25rem 0' }}><small>{points.length} reading(s) from {day(points[0].at)} to {day(points[points.length - 1].at)}{apart > 0 && `, about one every ${apart} day(s)`}</small></p>
      <details>
        <summary>All readings ({points.length})</summary>
        <Table rows={rows} rowKey={(r) => r.id} columns={[
          { header: 'Date', cell: (r) => day(r.at) },
          { header: 'Value', cell: (r) => text(r) },
          { header: 'Range on report', cell: (r) => printed(r) },
          { header: 'Source', cell: (r) => r.source },
          ...(flagged ? [{ header: 'For review', cell: (r: Point) => r.flags?.join('; ') || '—' }] : []),
        ]} />
      </details>
    </section>
  )
}
