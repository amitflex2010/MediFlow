import { Link, useParams } from 'react-router-dom'
import { TrendChart, type Series } from '../components/TrendChart'
import { Alert, Loading } from '../components/ui'
import { useLoad } from '../lib/useLoad'

/** The treating doctor's view of a patient's readings, with the clinic's limits marked. */
export function VisitTrends() {
  const { id } = useParams()
  const list = useLoad<Series[]>(`/appointments/${id}/health-trends`)
  return (
    <>
      <p><Link to={`/workspace/${id}`}>← Patient chart</Link></p>
      <h1>Readings over time</h1>
      <p>This clinic's readings, and those from other clinics that the patient shares. Marks show limits your clinic chose, for review; they are not a diagnosis.</p>
      {list.error && <Alert kind="error">{list.error}</Alert>}
      {!list.data && !list.error && <Loading />}
      <div className="cards">{list.data?.map((s) => <TrendChart key={`${s.key}-${s.unit}`} series={s} />)}</div>
    </>
  )
}
