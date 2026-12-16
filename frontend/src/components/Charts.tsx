import { useState } from 'react'
import type { Part } from '../lib/chartData'

const fmt = (v: number) => v.toLocaleString('en-IN', { maximumFractionDigits: 2 })
const sum = (parts: Part[], i: number) => parts.reduce((total, p) => total + p.values[i], 0)
/** "Completed 2 · Open 1", or just the number when there is one series. */
const spelled = (parts: Part[], i: number) => (parts.length === 1 ? fmt(parts[0].values[i]) : parts.filter((p) => p.values[i]).map((p) => `${p.name} ${fmt(p.values[i])}`).join(' · ') || '0')

export function Legend({ parts }: { parts: Part[] }) {
  if (parts.length < 2) return null
  return <p className="legend">{parts.map((p) => <span key={p.name}><i aria-hidden="true" style={{ background: p.colour }} />{p.name}</span>)}</p>
}

/** A short date for an axis: "17 Nov" for a day, "Nov 2026" for a month. */
const axis = (label: string) => {
  const day = label.length === 10, month = label.length === 7
  if (!day && !month) return label
  return new Date(`${label}${month ? '-01' : ''}T00:00:00Z`).toLocaleDateString([], { timeZone: 'UTC', month: 'short', ...(day ? { day: 'numeric' } : { year: 'numeric' }) })
}

/** Columns over time, stacked when there are parts. Values below zero hang under the baseline. */
export function Columns({ labels, parts, name }: { labels: string[]; parts: Part[]; name: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const totals = labels.map((_, i) => sum(parts, i))
  const top = Math.max(0, ...totals), bottom = Math.min(0, ...totals)
  const span = top - bottom || 1
  const zero = (top / span) * 100
  return (
    <>
      <Legend parts={parts} />
      <div className="columns" role="group" aria-label={`${name}, ${axis(labels[0])} to ${axis(labels[labels.length - 1])}`}>
        <div className="columns-scale" aria-hidden="true">
          <span style={{ top: 0 }}>{fmt(top)}</span>
          <span style={{ top: `${zero}%` }}>0</span>
          {bottom < 0 && <span style={{ top: '100%' }}>{fmt(bottom)}</span>}
        </div>
        <div className="columns-plot">
          <i className="columns-line" style={{ top: 0 }} /><i className="columns-line" style={{ top: `${zero / 2}%` }} /><i className="columns-line base" style={{ top: `${zero}%` }} />
          {top === 0 && bottom === 0 && <p className="columns-none">Nothing in this range</p>}
          {labels.map((label, i) => (
            <button key={label} type="button" className={`column${hover === i ? ' on' : ''}`} aria-label={`${axis(label)}: ${spelled(parts, i)}`}
              onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} onClick={() => setHover(i)}>
              {totals[i] !== 0 && (
                <span className={`column-bar${totals[i] < 0 ? ' under' : ''}`}
                  style={totals[i] > 0 ? { bottom: `${100 - zero}%`, height: `${(totals[i] / span) * 100}%` } : { top: `${zero}%`, height: `${(-totals[i] / span) * 100}%` }}>
                  {parts.map((p) => p.values[i] !== 0 && <i key={p.name} style={{ flexGrow: Math.abs(p.values[i]), background: p.colour }} />)}
                </span>
              )}
            </button>
          ))}
        </div>
      </div>
      <div className="columns-dates" aria-hidden="true"><span>{axis(labels[0])}</span>{labels.length > 2 && <span>{axis(labels[Math.floor(labels.length / 2)])}</span>}{labels.length > 1 && <span>{axis(labels[labels.length - 1])}</span>}</div>
      <p className="chart-readout" aria-live="polite">{hover !== null && <><strong>{axis(labels[hover])}</strong> · {spelled(parts, hover)}{parts.length > 1 && ` (total ${fmt(totals[hover])})`}</>}</p>
    </>
  )
}

/** One horizontal bar per name, longest first, with its figure written beside it. */
export function Bars({ labels, parts, money }: { labels: string[]; parts: Part[]; money?: boolean }) {
  const totals = labels.map((_, i) => sum(parts, i))
  const most = Math.max(1, ...totals)
  const order = labels.map((_, i) => i).sort((a, b) => totals[b] - totals[a])
  return (
    <>
      <Legend parts={parts} />
      <ul className="hbars">
        {order.map((i) => (
          <li key={labels[i]} title={spelled(parts, i)}>
            <span className="hbars-name">{labels[i]}</span>
            <strong>{money ? '₹' : ''}{fmt(totals[i])}</strong>
            <span className="hbars-track" role="img" aria-label={`${labels[i]}: ${spelled(parts, i)}`}>
              {parts.map((p) => p.values[i] > 0 && <i key={p.name} style={{ width: `${(p.values[i] / most) * 100}%`, background: p.colour }} />)}
            </span>
          </li>
        ))}
      </ul>
    </>
  )
}

/** Shares of a whole, with every share named and counted beside the ring. */
export function Donut({ slices, caption, money }: { slices: { name: string; colour: string; value: number }[]; caption: string; money?: boolean }) {
  const shown = slices.filter((s) => s.value > 0)
  const total = shown.reduce((t, s) => t + s.value, 0)
  const sign = money ? '₹' : ''
  if (!total) return <p className="muted">Nothing in this range</p>
  const R = 42, C = 2 * Math.PI * R
  const gap = shown.length > 1 ? 2 : 0
  return (
    <div className="donut">
      <svg viewBox="0 0 100 100" role="img" aria-label={`${caption}: ${shown.map((s) => `${s.name} ${sign}${fmt(s.value)}`).join(', ')}`}>
        {shown.map((s, i) => {
          const before = shown.slice(0, i).reduce((t, x) => t + x.value, 0)
          return <circle key={s.name} cx="50" cy="50" r={R} fill="none" stroke={s.colour} strokeWidth="14" strokeDasharray={`${Math.max(0.5, (s.value / total) * C - gap)} ${C}`} strokeDashoffset={-(before / total) * C} transform="rotate(-90 50 50)" />
        })}
        <text x="50" y="50" textAnchor="middle" className="donut-total" style={{ fontSize: sign && total >= 10000 ? 9 : 14 }}>{sign}{fmt(total)}</text>
        <text x="50" y="63" textAnchor="middle" className="donut-caption">{caption}</text>
      </svg>
      <ul>
        {shown.map((s) => <li key={s.name}><i aria-hidden="true" style={{ background: s.colour }} /><span>{s.name}</span><strong>{sign}{fmt(s.value)}</strong><small>{Math.round((s.value / total) * 100)}%</small></li>)}
      </ul>
    </div>
  )
}
