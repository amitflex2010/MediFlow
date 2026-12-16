export type Role = 'super_admin' | 'clinic_admin' | 'doctor' | 'receptionist' | 'patient'

export interface NavItem { label: string; to: string; roles: Role[] }

// Navigation is a convenience only; the backend enforces all access.
export const NAV: NavItem[] = [
  { label: 'Home', to: '/', roles: ['super_admin', 'clinic_admin', 'doctor', 'receptionist', 'patient'] },
  { label: 'Tenants', to: '/tenants', roles: ['super_admin'] },
  { label: 'Clinics', to: '/clinics', roles: ['clinic_admin', 'doctor', 'receptionist'] },
  { label: 'Doctors', to: '/doctors', roles: ['clinic_admin', 'doctor', 'receptionist'] },
  { label: 'My day', to: '/workspace', roles: ['doctor'] },
  { label: 'Reports to review', to: '/reports', roles: ['doctor'] },
  { label: 'My schedule', to: '/my/schedule', roles: ['doctor'] },
  { label: 'My doctor profile', to: '/my/doctor', roles: ['doctor'] },
  { label: 'Medicines', to: '/medicines', roles: ['clinic_admin', 'super_admin'] },
  { label: 'Lab tests', to: '/lab-tests', roles: ['clinic_admin', 'super_admin'] },
  { label: 'Specializations', to: '/specializations', roles: ['clinic_admin', 'super_admin'] },
  { label: 'Front desk', to: '/front-desk', roles: ['clinic_admin', 'receptionist'] },
  { label: 'Queue', to: '/queue', roles: ['clinic_admin', 'doctor', 'receptionist'] },
  { label: 'Appointments', to: '/appointments', roles: ['clinic_admin', 'doctor', 'receptionist'] },
  { label: 'Patients', to: '/patients', roles: ['clinic_admin', 'doctor', 'receptionist'] },
  { label: 'Billing', to: '/billing', roles: ['clinic_admin', 'receptionist'] },
  { label: 'Messages', to: '/messages', roles: ['clinic_admin'] },
  { label: 'Analytics', to: '/analytics', roles: ['clinic_admin'] },
  { label: 'My workload', to: '/workload', roles: ['doctor'] },
  { label: 'Health trends', to: '/my/health', roles: ['patient'] },
  { label: 'My timeline', to: '/my/timeline', roles: ['patient'] },
  { label: 'Book appointment', to: '/book', roles: ['patient'] },
  { label: 'My appointments', to: '/my/appointments', roles: ['patient'] },
  { label: 'My profiles', to: '/my/profiles', roles: ['patient'] },
  { label: 'My prescriptions', to: '/my/prescriptions', roles: ['patient'] },
  { label: 'My reports', to: '/my/reports', roles: ['patient'] },
  { label: 'Record sharing', to: '/my/sharing', roles: ['patient'] },
  { label: 'My bills', to: '/my/bills', roles: ['patient'] },
  { label: 'Assistant', to: '/my/assistant', roles: ['patient'] },
  { label: 'Notifications', to: '/my/notifications', roles: ['patient', 'clinic_admin', 'receptionist'] },
  { label: 'Tasks', to: '/tasks', roles: ['clinic_admin', 'doctor', 'receptionist'] },
  { label: 'AI agents', to: '/agents', roles: ['clinic_admin', 'doctor', 'receptionist', 'patient'] },
  { label: 'Users', to: '/users', roles: ['clinic_admin'] },
  { label: 'Audit log', to: '/audit', roles: ['clinic_admin', 'super_admin'] },
]

const PRIORITY: Role[] = ['super_admin', 'clinic_admin', 'doctor', 'receptionist', 'patient']
export const primaryRole = (roles: string[]): Role | null => PRIORITY.find((r) => roles.includes(r)) ?? null
export const navFor = (role: Role | null) => NAV.filter((n) => role && n.roles.includes(role))
