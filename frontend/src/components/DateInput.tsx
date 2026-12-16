import { useEffect, useRef, useState, type InputHTMLAttributes, type KeyboardEvent } from 'react'
import { addDays, addMonths, formatDay, localToday, monthGrid } from '../lib/dates'
import { Icon } from './icons'

const MONTHS = Array.from({ length: 12 }, (_, i) => formatDay(`2000-${String(i + 1).padStart(2, '0')}-01`, { month: 'long' }))
const WEEK = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']

/** A date field that can be typed into, with a calendar to pick from. The input stays native, so required, min and max still apply. */
export function DateInput(props: InputHTMLAttributes<HTMLInputElement>) {
  const input = useRef<HTMLInputElement>(null)
  const root = useRef<HTMLDivElement>(null)
  const [focus, setFocus] = useState('') // the highlighted day; empty while the calendar is closed
  const min = String(props.min ?? '1900-01-01')
  const max = String(props.max ?? `${Number(localToday().slice(0, 4)) + 5}-12-31`)
  const clamp = (d: string) => (d < min ? min : d > max ? max : d)
  const value = String(props.value ?? '')

  useEffect(() => {
    // move keyboard focus to the highlighted day, unless the person is using the month or year lists
    if (focus && !(document.activeElement instanceof HTMLSelectElement)) root.current?.querySelector<HTMLButtonElement>(`[data-day="${focus}"]`)?.focus()
  }, [focus])
  const isOpen = !!focus
  useEffect(() => {
    // inside a dialog or near the foot of a page, bring the whole calendar into sight
    if (isOpen) root.current?.querySelector('.calendar')?.scrollIntoView?.({ block: 'nearest' })
  }, [isOpen])
  useEffect(() => {
    if (!focus) return
    const away = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setFocus('') }
    document.addEventListener('pointerdown', away)
    return () => document.removeEventListener('pointerdown', away)
  }, [focus])

  const close = () => { setFocus(''); root.current?.querySelector<HTMLButtonElement>('.date-open')?.focus() }
  const pick = (day: string) => {
    // set through the browser's own setter so that React sees an ordinary edit
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input.current, day)
    input.current!.dispatchEvent(new Event('input', { bubbles: true }))
    close()
  }
  const keys = (e: KeyboardEvent) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); return }
    if (!(e.target as HTMLElement).dataset.day) return
    const step = ({ ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 } as Record<string, number>)[e.key]
    if (step) { e.preventDefault(); setFocus(clamp(addDays(focus, step))) }
    if (e.key === 'PageUp' || e.key === 'PageDown') { e.preventDefault(); setFocus(clamp(addMonths(focus, e.key === 'PageUp' ? -1 : 1))) }
  }
  const year = Number(focus.slice(0, 4))
  const month = Number(focus.slice(5, 7)) - 1
  const years = Array.from({ length: Number(max.slice(0, 4)) - Number(min.slice(0, 4)) + 1 }, (_, i) => Number(max.slice(0, 4)) - i)

  return (
    <div className="date" ref={root} onKeyDown={focus ? keys : undefined}>
      <input {...props} ref={input} type="date" />
      <button type="button" className="date-open" aria-label="Open calendar" aria-expanded={!!focus} disabled={props.disabled || props.readOnly}
        onClick={() => setFocus(focus ? '' : clamp(input.current?.value || localToday()))}>
        <Icon name="calendar" />
      </button>
      {focus && (
        <div className="calendar" role="group" aria-label="Calendar">
          <div className="calendar-head">
            <button type="button" aria-label="Previous month" onClick={() => setFocus(clamp(addMonths(focus, -1)))}><Icon name="left" size={16} /></button>
            <select aria-label="Month" value={month} onChange={(e) => setFocus(clamp(addMonths(focus, Number(e.target.value) - month)))}>
              {MONTHS.map((m, i) => <option key={m} value={i}>{m}</option>)}
            </select>
            <select aria-label="Year" value={year} onChange={(e) => setFocus(clamp(addMonths(focus, (Number(e.target.value) - year) * 12)))}>
              {years.map((y) => <option key={y}>{y}</option>)}
            </select>
            <button type="button" aria-label="Next month" onClick={() => setFocus(clamp(addMonths(focus, 1)))}><Icon name="right" size={16} /></button>
          </div>
          <div className="calendar-grid">
            {WEEK.map((d) => <span key={d} aria-hidden="true">{d}</span>)}
            {monthGrid(focus).map((d) => (
              <button key={d} type="button" data-day={d} tabIndex={d === focus ? 0 : -1} disabled={d < min || d > max}
                aria-label={formatDay(d, { dateStyle: 'full' })} aria-pressed={d === value}
                className={`${d.slice(0, 7) === focus.slice(0, 7) ? '' : 'other'}${d === localToday() ? ' today' : ''}`} onClick={() => pick(d)}>
                {Number(d.slice(8))}
              </button>
            ))}
          </div>
          <button type="button" className="linklike" disabled={localToday() < min || localToday() > max} onClick={() => pick(localToday())}>Today</button>
        </div>
      )}
    </div>
  )
}
