import type { IconName } from '../components/icons'
import type { NavItem } from './nav'

/** Where each menu entry sits and which picture it carries. Order inside a group follows the menu list. */
const PLACE: Record<string, [group: string, icon: IconName]> = {
  '/': ['', 'home'], '/front-desk': ['', 'desk'], '/workspace': ['', 'desk'],
  '/queue': ['Appointments', 'queue'], '/appointments': ['Appointments', 'calendar'], '/tasks': ['Appointments', 'check'],
  '/book': ['Appointments', 'add'], '/my/appointments': ['Appointments', 'calendar'],
  '/patients': ['People', 'people'], '/doctors': ['People', 'doctor'], '/users': ['People', 'people'], '/reports': ['People', 'file'],
  '/clinics': ['Clinic', 'clinic'], '/tenants': ['Clinic', 'clinic'], '/my/schedule': ['Clinic', 'calendar'], '/my/doctor': ['Clinic', 'doctor'],
  '/medicines': ['Clinic', 'pill'], '/lab-tests': ['Clinic', 'flask'], '/specializations': ['Clinic', 'heart'],
  '/billing': ['Business', 'bill'], '/messages': ['Business', 'message'], '/analytics': ['Business', 'chart'],
  '/workload': ['Business', 'chart'], '/audit': ['Business', 'file'],
  '/my/health': ['My health', 'chart'], '/my/timeline': ['My health', 'heart'], '/my/profiles': ['My health', 'people'],
  '/my/prescriptions': ['My health', 'pill'], '/my/reports': ['My health', 'file'], '/my/sharing': ['My health', 'share'],
  '/my/bills': ['My health', 'bill'],
  '/my/assistant': ['Help', 'spark'], '/my/notifications': ['Help', 'bell'], '/agents': ['Help', 'spark'],
}
const ORDER = ['', 'Appointments', 'People', 'My health', 'Clinic', 'Business', 'Help']

export function groupNav(items: NavItem[]) {
  return ORDER.map((title) => ({
    title,
    items: items.filter((n) => (PLACE[n.to]?.[0] ?? 'Help') === title).map((n) => ({ ...n, icon: PLACE[n.to]?.[1] ?? ('file' as IconName) })),
  })).filter((g) => g.items.length)
}
