export type Role = 'super_admin' | 'clinic_admin' | 'doctor' | 'receptionist' | 'patient'

export interface NavItem { label: string; to: string; roles: Role[] }

// Placeholder navigation; real items are added per sprint. Backend still enforces access.
export const NAV: NavItem[] = [
  { label: 'Home', to: '/', roles: ['super_admin', 'clinic_admin', 'doctor', 'receptionist', 'patient'] },
  { label: 'Tenants', to: '/tenants', roles: ['super_admin'] },
  { label: 'Clinic', to: '/clinic', roles: ['clinic_admin'] },
  { label: 'Appointments', to: '/appointments', roles: ['doctor', 'receptionist', 'patient'] },
]

export const navFor = (role: Role | null) => NAV.filter((n) => role && n.roles.includes(role))
