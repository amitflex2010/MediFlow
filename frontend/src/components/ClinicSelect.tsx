import { useState } from 'react'
import { useLoad } from '../lib/useLoad'

interface Clinic { id: string; name: string }

/** The staff member's clinics, with the first one chosen until they pick another. */
export function useClinic(initial = '') {
  const clinics = useLoad<Clinic[]>('/clinics')
  const [pick, setPick] = useState(initial)
  const clinicId = pick || clinics.data?.[0]?.id || ''
  const select = (
    <div>
      <label htmlFor="clinic"><strong>Clinic</strong></label><br />
      <select id="clinic" value={clinicId} onChange={(e) => setPick(e.target.value)}>{clinics.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
    </div>
  )
  return { clinicId, select, error: clinics.error }
}
