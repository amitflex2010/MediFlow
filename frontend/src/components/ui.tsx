import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from 'react'
import s from './ui.module.css'

export function Button({ variant, className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'secondary' }) {
  return <button {...p} className={`${s.btn} ${variant ? s.secondary : ''} ${className ?? ''}`} />
}

export function FormField({ label, id, error, ...p }: InputHTMLAttributes<HTMLInputElement> & { label: string; id: string; error?: string }) {
  return (
    <div className={s.field}>
      <label htmlFor={id}>{label}</label>
      <input id={id} aria-invalid={!!error} aria-describedby={error ? `${id}-err` : undefined} {...p} />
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
  return <div className={s.empty}><strong>{title}</strong>{hint && <p>{hint}</p>}</div>
}

export function Modal({ title, open, onClose, children }: { title: string; open: boolean; onClose: () => void; children: ReactNode }) {
  if (!open) return null
  return (
    <div className={s.backdrop} onClick={onClose}>
      <div className={s.modal} role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <h2>{title}</h2>
        {children}
        <Button variant="secondary" onClick={onClose}>Close</Button>
      </div>
    </div>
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
