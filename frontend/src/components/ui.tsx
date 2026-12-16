import { Children, useEffect, useRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from 'react'
import { buttonIcon } from '../lib/buttonIcon'
import { EmptyArt } from './art'
import { DateInput } from './DateInput'
import { Icon, type IconName } from './icons'
import s from './ui.module.css'

export const buttonClass = (variant?: 'secondary') => `${s.btn} ${variant ? s.secondary : ''}`

export function Button({ variant, className, icon, children, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'secondary'; icon?: IconName }) {
  const label = Children.toArray(children).filter((c) => typeof c === 'string' || typeof c === 'number').join('')
  const picture = icon ?? buttonIcon(label)
  return <button {...p} className={`${buttonClass(variant)} ${className ?? ''}`}>{picture && <Icon name={picture} size={16} />}{children}</button>
}

export function FormField({ label, id, error, ...p }: InputHTMLAttributes<HTMLInputElement> & { label: string; id: string; error?: string }) {
  return (
    <div className={s.field}>
      <label htmlFor={id}>{label}</label>
      {p.type === 'date'
        ? <DateInput id={id} aria-invalid={!!error} aria-describedby={error ? `${id}-err` : undefined} {...p} />
        : <input id={id} aria-invalid={!!error} aria-describedby={error ? `${id}-err` : undefined} {...p} />}
      {error && <span id={`${id}-err`} className={s.error} role="alert">{error}</span>}
    </div>
  )
}

export function Alert({ kind = 'info', children }: { kind?: 'error' | 'success' | 'info'; children: ReactNode }) {
  const prefix = { error: 'Error: ', success: 'Success: ', info: 'Note: ' }[kind] // not color alone
  return <div role={kind === 'error' ? 'alert' : 'status'} className={`${s.alert} ${s[`alert_${kind}`]}`}><strong>{prefix}</strong>{children}</div>
}

export function Loading({ label = 'Loading' }: { label?: string }) {
  return <p role="status"><span className={s.spinner} aria-hidden /> {label}…</p>
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return <div className={s.empty}><EmptyArt /><strong>{title}</strong>{hint && <p>{hint}</p>}</div>
}

// a native dialog: the browser keeps Tab inside it, closes it on Escape and hides the page behind
export function Modal({ title, open, onClose, children }: { title: string; open: boolean; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (!open) return
    const opener = document.activeElement as HTMLElement | null
    ref.current?.showModal?.() // absent in the test environment
    return () => opener?.focus() // back to where the person was
  }, [open])
  if (!open) return null
  return (
    <dialog ref={ref} className={s.modal} aria-label={title} onClose={onClose} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className={s.modalBody}>
        <h2>{title}</h2>
        {children}
        <Button variant="secondary" onClick={onClose}>Close</Button>
      </div>
    </dialog>
  )
}

export function Table<T>({ columns, rows, rowKey, empty }: { columns: { header: string; cell: (r: T) => ReactNode }[]; rows: T[]; rowKey: (r: T) => string; empty?: string }) {
  if (rows.length === 0) return <EmptyState title={empty ?? 'No records found'} />
  return (
    <table className={s.table}>
      <thead><tr>{columns.map((c) => <th key={c.header} scope="col">{c.header}</th>)}</tr></thead>
      <tbody>{rows.map((r) => <tr key={rowKey(r)}>{columns.map((c) => <td key={c.header} data-label={c.header}>{c.cell(r)}</td>)}</tr>)}</tbody>
    </table>
  )
}

/** A status as a dot and a word, so it never depends on colour alone. */
export function Status({ value }: { value: string }) {
  return <span className={`status ${value}`}>{value.replaceAll('_', ' ')}</span>
}
