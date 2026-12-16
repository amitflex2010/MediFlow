// Calendar dates are plain 'YYYY-MM-DD' strings; the arithmetic is done in UTC so no time zone can shift a day.
const at = (iso: string) => new Date(`${iso}T00:00:00Z`)
const out = (d: Date) => d.toISOString().slice(0, 10)

export function localToday() {
  const d = new Date()
  return out(new Date(d.getTime() - d.getTimezoneOffset() * 60000))
}
export const addDays = (iso: string, days: number) => out(new Date(at(iso).getTime() + days * 864e5))

/** The same day in another month, held inside that month's length. */
export function addMonths(iso: string, months: number) {
  const d = at(iso)
  const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + months + 1, 0))
  return out(new Date(Date.UTC(last.getUTCFullYear(), last.getUTCMonth(), Math.min(d.getUTCDate(), last.getUTCDate()))))
}

/** Six weeks starting on the Monday on or before the 1st. */
export function monthGrid(iso: string) {
  const first = `${iso.slice(0, 7)}-01`
  const start = addDays(first, -((at(first).getUTCDay() + 6) % 7))
  return Array.from({ length: 42 }, (_, i) => addDays(start, i))
}

export const formatDay = (iso: string, options: Intl.DateTimeFormatOptions) => at(iso).toLocaleDateString(undefined, { ...options, timeZone: 'UTC' })

export function ageOn(dob: string, today = localToday()) {
  const years = Number(today.slice(0, 4)) - Number(dob.slice(0, 4))
  return today.slice(5) < dob.slice(5) ? years - 1 : years
}
