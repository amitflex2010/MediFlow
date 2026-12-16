import { useState } from 'react'
import { Button, FormField, Loading } from './ui'
import { emptyReason } from '../lib/slots'
import { useLoad } from '../lib/useLoad'

export interface Slot { start_at: string; local_date: string; local_start: string; local_end: string }
interface Availability { timezone: string; slots: Slot[]; has_working_hours: boolean }

const iso = (d: Date) => d.toISOString().slice(0, 10)

/** Pick one open slot for a doctor at a clinic. `discover` uses the patient-facing endpoint. */
export function SlotPicker({ doctorId, clinicId, ctype, discover, picked, onPick }: {
  doctorId: string; clinicId: string; ctype: string; discover: boolean; picked?: string; onPick: (s: Slot) => void
}) {
  const [date, setDate] = useState(iso(new Date(Date.now() + 864e5)))
  const base = discover ? `/discover/doctors/${doctorId}/availability` : `/doctors/${doctorId}/availability`
  const shift = (days: number) => date && setDate(iso(new Date(new Date(date).getTime() + days * 864e5)))
  const to = iso(new Date(new Date(date).getTime() + 2 * 864e5))
  const { data, loading, error } = useLoad<Availability>(
    `${base}?clinic_id=${clinicId}&from_date=${date}&to_date=${to}&consultation_type=${ctype}`, !!date,
  )
  const byDay = new Map<string, Slot[]>()
  data?.slots.forEach((s) => byDay.set(s.local_date, [...(byDay.get(s.local_date) ?? []), s]))
  return (
    <div>
      <div className="actions" style={{ alignItems: 'flex-end', marginBottom: '1rem' }}>
        <div style={{ marginBottom: '-1rem' }}><FormField id="slot-date" label="Show slots from" type="date" value={date} onChange={(e) => setDate(e.target.value)} /></div>
        <Button type="button" variant="secondary" onClick={() => shift(-3)}>Earlier days</Button>
        <Button type="button" variant="secondary" onClick={() => shift(3)}>Later days</Button>
      </div>
      {loading && <Loading />}
      {error && <p role="alert">{error}</p>}
      {!loading && data && byDay.size === 0 && <p role="status">{emptyReason(data.has_working_hours, discover)}</p>}
      {[...byDay].map(([day, slots]) => (
        <div key={day} className="slot-day">
          <strong>{new Date(day + 'T00:00').toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}</strong>
          <div className="slots">
            {slots.map((s) => (
              <button key={s.start_at} type="button" className="slot" onClick={() => onPick(s)} aria-pressed={picked === s.start_at}>
                {s.local_start}
              </button>
            ))}
          </div>
        </div>
      ))}
      {data && <p className="muted" style={{ fontSize: '.875rem' }}>Times are in the clinic's time zone ({data.timezone}).</p>}
    </div>
  )
}
