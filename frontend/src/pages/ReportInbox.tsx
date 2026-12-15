import { useState } from 'react'
import { ReportCard, type Report } from '../components/Reports'
import { Alert, Loading } from '../components/ui'
import { useLoad } from '../lib/useLoad'

/** New reports waiting for the doctor's review. */
export function ReportInbox() {
  const [all, setAll] = useState(false)
  const list = useLoad<Report[]>(`/doctor/reports?unreviewed=${!all}`)
  return (
    <>
      <h1>Reports to review</h1>
      <label><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> Include reviewed reports</label>
      {list.error && <Alert kind="error">{list.error}</Alert>}
      {list.loading && !list.data ? <Loading /> : list.data?.length === 0 && <p>Nothing waiting for review.</p>}
      {list.data?.map((r) => (
        <section key={r.id} aria-label={r.patient_name}>
          <h2>{r.patient_name}</h2>
          <ReportCard report={r} doctor onChange={list.reload} />
        </section>
      ))}
    </>
  )
}
