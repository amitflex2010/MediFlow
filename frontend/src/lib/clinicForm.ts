export const DAYS = [['mon', 'Monday'], ['tue', 'Tuesday'], ['wed', 'Wednesday'], ['thu', 'Thursday'], ['fri', 'Friday'], ['sat', 'Saturday'], ['sun', 'Sunday']] as const
export const ADDRESS = [['line1', 'Address line 1'], ['line2', 'Address line 2'], ['city', 'City'], ['state', 'State'], ['postal_code', 'PIN code'], ['country', 'Country']] as const

export interface Period { open: string; close: string }
export interface Clinic {
  id: string; name: string; code: string; status: string; timezone: string
  phone: string | null; email: string | null
  address: Record<string, string | null>
  operating_hours: Record<string, Period[]>
  settings: Record<string, unknown> & { booking?: Record<string, unknown> }
}
export interface ClinicForm {
  name: string; phone: string; email: string; timezone: string
  address: Record<string, string>
  hours: Record<string, Period[]>
  windowDays: string; noticeHours: string; cutoffHours: string // empty: the standard rule
}

const hoursText = (minutes: unknown) => (typeof minutes === 'number' ? String(minutes / 60) : '')

export function toForm(c: Clinic): ClinicForm {
  const b = c.settings.booking ?? {}
  return {
    name: c.name, phone: c.phone ?? '', email: c.email ?? '', timezone: c.timezone,
    address: Object.fromEntries(ADDRESS.map(([k]) => [k, c.address[k] ?? ''])),
    hours: Object.fromEntries(DAYS.map(([d]) => [d, c.operating_hours[d] ?? []])),
    windowDays: typeof b.window_days === 'number' ? String(b.window_days) : '',
    noticeHours: hoursText(b.min_notice_minutes),
    cutoffHours: hoursText(b.cancel_cutoff_minutes),
  }
}

/** Why the hours cannot be saved, in words for the person; empty when they can. */
export function hoursProblem(f: ClinicForm): string {
  for (const [day, name] of DAYS) {
    const periods = [...(f.hours[day] ?? [])].sort((a, b) => a.open.localeCompare(b.open))
    if (periods.some((p) => p.open >= p.close)) return `${name}: closing time must be after opening time.`
    if (periods.some((p, i) => i > 0 && p.open < periods[i - 1].close)) return `${name}: the periods overlap.`
  }
  return ''
}

/** The next period starts where the last one ends, so adding one never overlaps by itself. */
export function nextPeriod(periods: Period[]): Period {
  const from = periods.at(-1)?.close
  if (!from) return { open: '09:00', close: '17:00' }
  const hour = Number(from.slice(0, 2))
  return { open: from, close: hour >= 21 ? '23:59' : `${String(hour + 3).padStart(2, '0')}${from.slice(2)}` }
}

/** The server replaces `settings` as a whole, so everything else in the current one is carried over. */
export function toPatch(f: ClinicForm, current: Clinic) {
  const booking: Record<string, unknown> = { ...current.settings.booking }
  const put = (key: string, text: string, per = 1) => {
    if (text.trim() === '') delete booking[key]
    else booking[key] = Math.round(Number(text) * per)
  }
  put('window_days', f.windowDays)
  put('min_notice_minutes', f.noticeHours, 60)
  put('cancel_cutoff_minutes', f.cutoffHours, 60)
  return {
    name: f.name.trim(),
    phone: f.phone.trim() || null,
    email: f.email.trim() || null,
    timezone: f.timezone.trim(),
    address: Object.fromEntries(Object.entries(f.address).filter(([, v]) => v.trim()).map(([k, v]) => [k, v.trim()])),
    // a day with no hours is closed; no hours on any day means the clinic does not limit doctors
    operating_hours: Object.fromEntries(Object.entries(f.hours).filter(([, periods]) => periods.length)),
    settings: { ...current.settings, booking },
  }
}
