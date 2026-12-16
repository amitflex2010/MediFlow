import { Link } from 'react-router-dom'
import { AnalyticsReport } from '../components/AnalyticsReport'
import { Alert, Table } from '../components/ui'
import { useLoad } from '../lib/useLoad'

interface Item { appointment_id: string; patient_name: string; clinic_name: string; measure: string; reading: string; at: string; note: string }

/** A doctor's own workload, and patients whose latest reading is outside their clinic's limit. */
export function Workload() {
  const review = useLoad<Item[]>('/analytics/review-list')
  return (
    <>
      <h1>My workload</h1>
      <section aria-label="Readings for review">
        <h2>Readings for review</h2>
        <p>Your patients of the past 90 days whose latest reading is outside a limit set by the clinic. This is not a diagnosis.</p>
        {review.error && <Alert kind="error">{review.error}</Alert>}
        <Table rows={review.data ?? []} rowKey={(r) => `${r.appointment_id}-${r.measure}`} empty="Nothing to review" columns={[
          { header: 'Patient', cell: (r) => <><Link to={`/workspace/${r.appointment_id}/trends`}>{r.patient_name}</Link><br /><small>{r.clinic_name}</small></> },
          { header: 'Reading', cell: (r) => <>{r.measure}: <strong>{r.reading}</strong></> },
          { header: 'Why', cell: (r) => r.note },
          { header: 'Date', cell: (r) => new Date(r.at).toLocaleDateString([], { dateStyle: 'medium' }) },
        ]} />
      </section>
      <AnalyticsReport path="/analytics/workload" params={{}} csvName="workload" />
    </>
  )
}
