import { useId, useState, type KeyboardEvent, type ReactNode } from 'react'
import { formatDay } from '../lib/dates'
import { Icon, type IconName } from './icons'

export function PageHead({ icon, title, lead, children }: { icon: IconName; title: string; lead?: string; children?: ReactNode }) {
  return (
    <div className="page-head">
      <div className="page-title">
        <span className="tile" aria-hidden="true"><Icon name={icon} size={22} /></span>
        <div><h1>{title}</h1>{lead && <p>{lead}</p>}</div>
      </div>
      {children && <div className="actions">{children}</div>}
    </div>
  )
}

export function Card({ title, icon, action, children }: { title: string; icon: IconName; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="card" aria-label={title}>
      <header className="card-head">
        <span className="tile small" aria-hidden="true"><Icon name={icon} /></span>
        <h2>{title}</h2>
        {action}
      </header>
      {children}
    </section>
  )
}

const initials = (name: string) => name.split(' ').filter(Boolean).map((w) => w[0]).slice(0, 2).join('').toUpperCase()
export const Avatar = ({ name, large }: { name: string; large?: boolean }) => <span className={`avatar${large ? ' large' : ''}`} aria-hidden="true">{initials(name)}</span>

/** A calendar page: month over day. */
export function DateTile({ iso, timeZone }: { iso: string; timeZone?: string }) {
  const local = new Date(iso).toLocaleDateString('en-CA', { timeZone }) // YYYY-MM-DD in that zone
  return (
    <span className="date-tile">
      <small>{formatDay(local, { month: 'short' })}</small>
      <b>{Number(local.slice(8))}</b>
      <small>{formatDay(local, { weekday: 'short' })}</small>
    </span>
  )
}

/** One choice from a few, as pills. Real radio buttons underneath, so arrow keys work. */
export function Choice({ legend, options, value, onChange, avatars }: { legend: string; options: [value: string, label: string][]; value: string; onChange: (v: string) => void; avatars?: boolean }) {
  const name = useId()
  return (
    <fieldset className="choice">
      <legend>{legend}</legend>
      {options.map(([v, label]) => (
        <label key={v}>
          <input type="radio" name={name} value={v} checked={v === value} onChange={() => onChange(v)} />
          {avatars && v && <Avatar name={label.replace(/\(.*/, '')} />}
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  )
}

export function Tabs({ label, tabs }: { label: string; tabs: { id: string; title: string; icon: IconName; body: ReactNode }[] }) {
  const [at, setAt] = useState(tabs[0].id)
  const base = useId()
  const current = tabs.find((t) => t.id === at) ?? tabs[0]
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
    if (!step) return
    const next = (tabs.indexOf(current) + step + tabs.length) % tabs.length
    setAt(tabs[next].id)
    e.currentTarget.querySelectorAll('button')[next].focus()
  }
  return (
    <div className="tabs">
      <div role="tablist" aria-label={label} onKeyDown={keys}>
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" id={`${base}-${t.id}`} aria-selected={t === current} aria-controls={`${base}-panel`} tabIndex={t === current ? 0 : -1} onClick={() => setAt(t.id)}>
            <Icon name={t.icon} />{t.title}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${base}-panel`} aria-labelledby={`${base}-${current.id}`} key={current.id}>{current.body}</div>
    </div>
  )
}
