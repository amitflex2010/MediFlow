import { useId, useState } from 'react'
import { Icon } from './icons'
import { Table } from './ui'

export interface Point { at: string; value: number; value2: number | null; source: string; ref_low: number | null; ref_high: number | null; flags?: string[] }
export interface Series { key: string; label: string; unit: string | null; points: Point[] }

const W = 360, H = 170, LEFT = 38, RIGHT = 12, TOP = 10, BOTTOM = 24
const BLUE = '#257de0', ORANGE = '#f47230' // checked for colour-blind separation; the table is the text alternative
const day = (iso: string) => new Date(iso).toLocaleDateString([], { dateStyle: 'medium' })
const short = (iso: string) => new Date(iso).toLocaleDateString([], { day: 'numeric', month: 'short' })
const round = (v: number) => Math.round(v * 10) / 10
/** A plain difference, never a judgement: "+4", "−2", "no change". */
const change = (d: number) => (round(d) === 0 ? 'no change' : `${d > 0 ? '+' : '−'}${Math.abs(round(d))}`)
const isHeart = /pressure|pulse|heart/i
const printed = (p: Point) => (p.ref_low != null && p.ref_high != null ? `${p.ref_low} – ${p.ref_high}` : p.ref_low != null ? `≥ ${p.ref_low}` : p.ref_high != null ? `≤ ${p.ref_high}` : '—')

/** A card for every measure that has readings; the rest are only named, so they do not fill the page. */
export function TrendGrid({ series }: { series: Series[] }) {
  const empty = series.filter((s) => s.points.length === 0)
  return (
    <>
      <div className="cards fill">{series.filter((s) => s.points.length > 0).map((s) => <TrendChart key={`${s.key}-${s.unit}`} series={s} />)}</div>
      {empty.length > 0 && <div className="trend-missing"><strong>No readings in this period</strong><p className="chips">{empty.map((s) => <span key={`${s.key}-${s.unit}`}>{s.label}</span>)}</p></div>}
    </>
  )
}

/** One measure over time, with a table of the same readings. No reading is judged. */
export function TrendChart({ series }: { series: Series }) {
  const [hover, setHover] = useState<number | null>(null)
  const fill = useId()
  const { points, unit, label } = series
  const pressure = points.some((p) => p.value2 != null)
  const title = `${label}${unit ? ` (${unit})` : ''}`
  const heading = (
    <header className="card-head">
      <span className="tile small" aria-hidden="true"><Icon name={isHeart.test(label) ? 'heart' : 'chart'} /></span>
      <h2>{label}</h2>
      {points.length > 0 && <span className="pill">{points.length} reading{points.length > 1 ? 's' : ''}</span>}
    </header>
  )
  if (points.length === 0) {
    return <section className="card trend" aria-label={title}>{heading}<p className="muted">No readings in this period.</p></section>
  }
  const times = points.map((p) => new Date(p.at).getTime())
  const values = points.flatMap((p) => (p.value2 == null ? [p.value] : [p.value, p.value2]))
  const min = Math.min(...values), max = Math.max(...values)
  const pad = (max - min) * 0.15 || Math.abs(max) * 0.05 || 1
  const lo = min - pad, hi = max + pad
  const first = times[0], last = times[times.length - 1]
  const x = (t: number) => (first === last ? (LEFT + W - RIGHT) / 2 : LEFT + ((t - first) / (last - first)) * (W - LEFT - RIGHT))
  const y = (v: number) => TOP + (1 - (v - lo) / (hi - lo)) * (H - TOP - BOTTOM)
  const line = (get: (p: Point) => number) => points.map((p, i) => `${x(times[i])},${y(get(p))}`).join(' ')
  const lines: [string, (p: Point) => number, string][] = pressure
    ? [['Systolic', (p) => p.value, BLUE], ['Diastolic', (p) => p.value2 as number, ORANGE]]
    : [[label, (p) => p.value, BLUE]]
  const reading = (p: Point) => (p.value2 == null ? `${p.value}` : `${p.value}/${p.value2}`)
  const text = (p: Point) => `${reading(p)}${unit ? ` ${unit}` : ''}`
  const at = hover ?? points.length - 1
  const shown = points[at]
  const before = at > 0 ? points[at - 1] : null
  const flagged = points.some((p) => p.flags?.length)
  const rows = points.map((p, i) => ({ ...p, id: `${p.at}-${i}` })).reverse()
  return (
    <section className="card trend" aria-label={title}>
      {heading}
      <div className="trend-now" aria-live="polite">
        <small>{at === points.length - 1 ? 'Latest' : 'Reading'} · {day(shown.at)}</small>
        <p className="trend-value"><strong>{reading(shown)}</strong>{unit && <span>{unit}</span>}</p>
        {before && <p className="trend-change">{change(shown.value - before.value)}{shown.value2 != null && before.value2 != null && ` / ${change(shown.value2 - before.value2)}`} since {short(before.at)}</p>}
        <small className="trend-source">{shown.source}</small>
        {!!shown.flags?.length && <p className="trend-flag"><strong>□ For review: </strong>{shown.flags.join('; ')}</p>}
      </div>
      {points.length === 1 ? <p className="trend-single">One reading so far. A line appears after the next one.</p> : (
        <>
          {pressure && <p className="trend-legend">{lines.map(([name, , colour]) => <span key={name}><i aria-hidden="true" style={{ background: colour }} />{name}</span>)}</p>}
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}: ${points.length} reading(s) from ${day(points[0].at)} to ${day(points[points.length - 1].at)}. The table below lists them.`}>
            <defs>
              <linearGradient id={fill} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stopColor={BLUE} stopOpacity=".22" /><stop offset="1" stopColor={BLUE} stopOpacity="0" />
              </linearGradient>
            </defs>
            {[min, (min + max) / 2, max].filter((v, i, all) => all.indexOf(v) === i).map((v) => (
              <g key={v}>
                <line x1={LEFT} x2={W - RIGHT} y1={y(v)} y2={y(v)} stroke="#e1eae9" strokeDasharray="3 4" />
                <text x={LEFT - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="#4d6366">{round(v)}</text>
              </g>
            ))}
            <text x={LEFT} y={H - 6} fontSize="11" fill="#4d6366">{short(points[0].at)}</text>
            {first !== last && <text x={W - RIGHT} y={H - 6} textAnchor="end" fontSize="11" fill="#4d6366">{short(points[points.length - 1].at)}</text>}
            {hover != null && <line x1={x(times[hover])} x2={x(times[hover])} y1={TOP} y2={H - BOTTOM} stroke="#8aa3a1" />}
            {!pressure && <polygon points={`${x(first)},${H - BOTTOM} ${line((p) => p.value)} ${x(last)},${H - BOTTOM}`} fill={`url(#${fill})`} />}
            {lines.map(([name, get, colour]) => (
              <g key={name}>
                <polyline points={line(get)} fill="none" stroke={colour} strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                {points.map((p, i) => <circle key={i} cx={x(times[i])} cy={y(get(p))} r={i === at ? 5.5 : 4} fill={i === at ? colour : '#fff'} stroke={i === at ? '#fff' : colour} strokeWidth="2" />)}
                {points.map((p, i) => !!p.flags?.some((f) => !pressure || f.startsWith(name.toLowerCase())) && <rect key={`f${i}`} x={x(times[i]) - 8} y={y(get(p)) - 8} width="16" height="16" rx="2" fill="none" stroke="#11282b" strokeWidth="1.5" />)}
              </g>
            ))}
            {points.map((p, i) => <rect key={i} x={x(times[i]) - 12} y={TOP} width="24" height={H - TOP - BOTTOM} fill="transparent" tabIndex={0} aria-label={`${day(p.at)}: ${text(p)}${p.flags?.length ? `, ${p.flags.join('; ')}` : ''}`} onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onClick={() => setHover(i)} onMouseLeave={() => setHover(null)} onBlur={() => setHover(null)} />)}
          </svg>
          <dl className="trend-range">
            {lines.map(([name, get]) => {
              const all = points.map(get)
              return <div key={name}><dt>{pressure ? `${name} range` : 'Range'}</dt><dd>{Math.min(...all) === Math.max(...all) ? Math.min(...all) : `${Math.min(...all)} – ${Math.max(...all)}`}</dd></div>
            })}
            <div><dt>Since</dt><dd>{day(points[0].at)}</dd></div>
          </dl>
        </>
      )}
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
