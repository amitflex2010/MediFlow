import { useAuth } from '../lib/auth'
import { PatientHome } from './PatientHome'

export function Home() {
  const { me, role } = useAuth()
  if (me && role === 'patient') return <PatientHome />
  return (
    <>
      <h1>Welcome{me ? `, ${me.full_name}` : ' to MediFlow'}</h1>
      <p>{me ? `You are signed in as ${role?.replace('_', ' ')}. Use the menu to continue.` : 'Please sign in to continue.'}</p>
    </>
  )
}
