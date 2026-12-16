import { Link } from 'react-router-dom'
import { ClinicArt } from '../components/art'
import { Icon, type IconName } from '../components/icons'
import { useAuth } from '../lib/auth'
import type { Role } from '../lib/nav'
import { PatientHome } from './PatientHome'

/** The first things each kind of staff does in a day. */
const SHORTCUTS: Partial<Record<Role, [string, string, IconName][]>> = {
  receptionist: [['/appointments/new', 'Book / walk-in', 'add'], ['/front-desk', 'Front desk', 'desk'], ['/patients', 'Patients', 'people'], ['/queue', 'Queue', 'queue']],
  clinic_admin: [['/front-desk', 'Front desk', 'desk'], ['/clinics', 'Clinics', 'clinic'], ['/doctors', 'Doctors', 'doctor'], ['/analytics', 'Analytics', 'chart']],
  doctor: [['/workspace', 'My day', 'desk'], ['/reports', 'Reports to review', 'file'], ['/my/schedule', 'My schedule', 'calendar']],
  super_admin: [['/tenants', 'Tenants', 'clinic'], ['/audit', 'Audit log', 'file']],
}

export function Home() {
  const { me, role } = useAuth()
  if (me && role === 'patient') return <PatientHome />
  return (
    <>
      <div className="banner">
        <div>
          <h1>Welcome{me ? `, ${me.full_name}` : ' to MediFlow'}</h1>
          <p>{me ? `You are signed in as ${role?.replace('_', ' ')}.` : 'Please sign in to continue.'}</p>
        </div>
        <ClinicArt />
      </div>
      {me && role && (
        <ul className="shortcuts">
          {SHORTCUTS[role]?.map(([to, label, icon]) => <li key={to}><Link to={to}><span><Icon name={icon} size={26} /></span>{label}</Link></li>)}
        </ul>
      )}
    </>
  )
}
