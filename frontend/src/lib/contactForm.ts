import { ADDRESS } from './clinicForm'

export const EMERGENCY = [['name', 'Emergency contact name'], ['relationship', 'Relationship to patient'], ['mobile', 'Emergency contact mobile']] as const

export interface Contact {
  mobile: string | null; email: string | null
  address: Record<string, string | null | undefined>
  emergency_contact: Record<string, string | null | undefined>
}
export interface ContactForm { mobile: string; email: string; address: Record<string, string>; emergency: Record<string, string> }

export const toContactForm = (c: Contact): ContactForm => ({
  mobile: c.mobile ?? '', email: c.email ?? '',
  address: Object.fromEntries(ADDRESS.map(([k]) => [k, c.address[k] ?? ''])),
  emergency: Object.fromEntries(EMERGENCY.map(([k]) => [k, c.emergency_contact[k] ?? ''])),
})

/** An emptied box is sent as null, which removes the value. */
export function toContactPatch(f: ContactForm) {
  const clean = (o: Record<string, string>) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v.trim() || null]))
  return { mobile: f.mobile.trim() || null, email: f.email.trim() || null, address: clean(f.address), emergency_contact: clean(f.emergency) }
}
