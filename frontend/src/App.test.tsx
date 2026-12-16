import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { Guard } from './App'
import { AnalyticsReport } from './components/AnalyticsReport'
import { DateInput } from './components/DateInput'
import { Alert, Table } from './components/ui'
import * as auth from './lib/auth'
import { toContactForm, toContactPatch } from './lib/contactForm'
import { emptyReason } from './lib/slots'
import { addMonths, ageOn, monthGrid } from './lib/dates'
import { buttonIcon } from './lib/buttonIcon'
import { seriesFrom } from './lib/chartData'
import { hoursProblem, nextPeriod, toForm, toPatch, type Clinic } from './lib/clinicForm'
import { navFor, primaryRole } from './lib/nav'

const state = (over: Partial<ReturnType<typeof auth.useAuth>>) =>
  vi.spyOn(auth, 'useAuth').mockReturnValue({
    me: null, role: null, loading: false, can: () => false, login: vi.fn(), logout: vi.fn(), adoptToken: vi.fn(), ...over,
  })

describe('ui', () => {
  it('shows empty state in table', () => {
    render(<Table columns={[]} rows={[]} rowKey={() => ''} empty="Nothing here" />)
    expect(screen.getByText('Nothing here')).toBeInTheDocument()
  })
  it('alert text is not color-only', () => {
    render(<Alert kind="error">boom</Alert>)
    expect(screen.getByRole('alert')).toHaveTextContent('Error: boom')
  })
})

describe('clinic form', () => {
  const clinic: Clinic = {
    id: 'c1', name: 'Main', code: 'MAIN', status: 'active', timezone: 'Asia/Kolkata', phone: '123', email: null,
    address: { city: 'Pune' }, operating_hours: { mon: [{ open: '09:00', close: '13:00' }, { open: '17:00', close: '20:00' }] },
    settings: { notifications: { daily_summary: true }, booking: { min_notice_minutes: 90 } },
  }
  it('saves what it loaded without dropping other settings or a second period', () => {
    const body = toPatch(toForm(clinic), clinic)
    expect(body.settings).toEqual(clinic.settings)
    expect(body.operating_hours).toEqual(clinic.operating_hours)
    expect(body.address).toEqual({ city: 'Pune' })
  })
  it('empty boxes mean none: cleared contact, standard rule, no hours', () => {
    const form = { ...toForm(clinic), phone: ' ', noticeHours: '', cutoffHours: '1.5', hours: { mon: [] } }
    const body = toPatch(form, clinic)
    expect(body.phone).toBeNull()
    expect(body.operating_hours).toEqual({})
    expect(body.settings.booking).toEqual({ cancel_cutoff_minutes: 90 })
  })
  it('refuses overlapping periods and never creates one by adding', () => {
    const form = toForm(clinic)
    expect(hoursProblem(form)).toBe('')
    const twice = { ...form, hours: { mon: [{ open: '09:00', close: '17:00' }, { open: '09:00', close: '17:00' }] } }
    expect(hoursProblem(twice)).toBe('Monday: the periods overlap.')
    expect(nextPeriod([{ open: '09:00', close: '13:00' }])).toEqual({ open: '13:00', close: '16:00' })
  })
})

describe('patient contact form', () => {
  it('keeps what it loaded and sends an emptied box as null', () => {
    const form = toContactForm({ mobile: '+919876543210', email: 'a@b.in', address: { city: 'Pune', state: 'MH' }, emergency_contact: { name: 'Ravi' } })
    expect(toContactPatch(form).address).toMatchObject({ city: 'Pune', state: 'MH', line1: null })
    expect(toContactPatch({ ...form, email: ' ' })).toMatchObject({ mobile: '+919876543210', email: null, emergency_contact: { name: 'Ravi', mobile: null } })
  })
})

describe('empty slot list', () => {
  it('says when trying another date cannot help', () => {
    expect(emptyReason(true, false)).toContain('Try another date')
    expect(emptyReason(false, false)).toContain('no working hours')
    expect(emptyReason(false, true)).toContain('contact the clinic')
  })
})

describe('calendar dates', () => {
  it('cannot change a read-only date', () => {
    render(<DateInput aria-label="Follow-up" readOnly value="2027-01-10" onChange={() => {}} />)
    expect(screen.getByRole('button', { name: 'Open calendar' })).toBeDisabled()
  })
  it('never slips a day', () => {
    expect(addMonths('2027-01-31', 1)).toBe('2027-02-28')
    expect(new Date(`${monthGrid('2027-01-15')[0]}T00:00:00Z`).getUTCDay()).toBe(1) // a Monday
    expect(ageOn('2009-03-10', '2027-03-09')).toBe(17)
    expect(ageOn('2009-03-10', '2027-03-10')).toBe(18)
  })
})

describe('analytics charts', () => {
  it('splits a table into stacked parts that add up to the total', () => {
    const columns = ['Day', 'Appointments', 'Completed', 'Cancelled', 'No-show']
    const rows = [['2027-01-01', 5, 2, 1, 1], ['2027-01-02', 0, 0, 0, 0]]
    const parts = seriesFrom(columns, rows, 1)
    expect(parts.map((s) => [s.name, s.values])).toEqual([['Completed', [2, 0]], ['Open', [1, 0]], ['Cancelled', [1, 0]], ['No-show', [1, 0]]])
    // a money table has no statuses: one series, negatives kept
    expect(seriesFrom(['Day', 'Net ₹', 'Received ₹'], [['2027-01-01', -50, 0]], 1).map((s) => [s.name, s.values])).toEqual([['Net ₹', [-50]]])
  })
})

describe('printing a report', () => {
  it('includes the folded tables, then folds them again', async () => {
    const data = { date_from: '2026-12-01', date_to: '2026-12-17', stats: [], tables: [
      { title: 'By doctor', columns: ['Doctor', 'Appointments'], rows: [['Demo Doctor', 6]], chart: null },
      { title: 'By service', columns: ['Service', 'Billed ₹'], rows: [['ECG', 420]], chart: null },
    ] }
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(data), { headers: { 'Content-Type': 'application/json' } })))
    render(<AnalyticsReport path="/analytics/appointments" params={{}} csvName="appointments" />)
    const [first, second] = (await screen.findAllByText('Table')).map((s) => s.closest('details')!)
    second.open = true // the reader had this one open already
    fireEvent(window, new Event('beforeprint'))
    fireEvent(window, new Event('beforeprint'))
    expect([first.open, second.open]).toEqual([true, true])
    fireEvent(window, new Event('afterprint'))
    expect([first.open, second.open]).toEqual([false, true])
    vi.unstubAllGlobals()
  })
})

describe('button pictures', () => {
  it('matches the action, and undoing is not shown as doing', () => {
    expect(buttonIcon('Save clinic')).toBe('save')
    expect(buttonIcon('Undo check-in')).toBe('undo')
    expect(buttonIcon('Check in')).toBe('tick')
    expect(buttonIcon('Something else')).toBeUndefined()
  })
})

describe('role-aware navigation', () => {
  it('limits menu by role', () => {
    expect(navFor('super_admin').map((n) => n.label)).toContain('Tenants')
    expect(navFor('doctor').map((n) => n.label)).not.toContain('Users')
    expect(navFor('doctor').map((n) => n.label)).toContain('Patients')
    expect(navFor('receptionist').map((n) => n.label)).not.toContain('Specializations')
    expect(navFor('clinic_admin').map((n) => n.label)).toContain('Doctors')
    expect(navFor('receptionist').map((n) => n.label)).toContain('Appointments')
    expect(navFor('receptionist').map((n) => n.label)).toContain('Front desk')
    expect(navFor('doctor').map((n) => n.label)).toContain('Queue')
    expect(navFor('doctor').map((n) => n.label)).toContain('My day')
    expect(navFor('clinic_admin').map((n) => n.label)).toContain('Medicines')
    expect(navFor('receptionist').map((n) => n.label)).not.toContain('Medicines')
    expect(navFor('patient').map((n) => n.label)).toContain('Record sharing')
    expect(navFor('receptionist').map((n) => n.label)).not.toContain('My day')
    expect(navFor('doctor').map((n) => n.label)).not.toContain('Front desk')
    expect(navFor('patient').map((n) => n.label)).not.toContain('Appointments')
    expect(navFor('patient').map((n) => n.label)).toEqual(['Home', 'Health trends', 'My timeline', 'Book appointment', 'My appointments', 'My profiles', 'My prescriptions', 'My reports', 'Record sharing', 'My bills', 'Assistant', 'Notifications', 'AI agents'])
    expect(navFor('doctor').map((n) => n.label)).toContain('Reports to review')
    expect(navFor('receptionist').map((n) => n.label)).not.toContain('Lab tests')
    expect(navFor(null)).toEqual([])
  })
  it('picks the highest role', () => {
    expect(primaryRole(['doctor', 'clinic_admin'])).toBe('clinic_admin')
    expect(primaryRole([])).toBeNull()
  })
})

describe('route guard', () => {
  const me = { id: '1', email: 'a@b.c', full_name: 'A', tenant_id: null, roles: [], permissions: [] }
  it('blocks a role that is not allowed', () => {
    state({ me, role: 'receptionist' })
    render(<MemoryRouter><Guard roles={['clinic_admin']}><p>secret</p></Guard></MemoryRouter>)
    expect(screen.queryByText('secret')).toBeNull()
    expect(screen.getByText('Not authorised')).toBeInTheDocument()
  })
  it('renders for an allowed role', () => {
    state({ me, role: 'clinic_admin' })
    render(<MemoryRouter><Guard roles={['clinic_admin']}><p>secret</p></Guard></MemoryRouter>)
    expect(screen.getByText('secret')).toBeInTheDocument()
  })
})
