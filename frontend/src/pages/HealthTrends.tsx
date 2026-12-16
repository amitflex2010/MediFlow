import { useState } from 'react'
import { ClosedNote } from '../components/ClosedNote'
import { PageHead } from '../components/portal'
import { ProfileSelect, type Profile } from '../components/ProfileSelect'
import { TrendGrid, type Series } from '../components/TrendChart'
import { Alert, EmptyState, FormField, Loading } from '../components/ui'
import { useLoad } from '../lib/useLoad'

/** Recorded readings over time. Values are shown as recorded; the page does not interpret them. */
export function HealthTrends() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [pick, setPick] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const pid = pick || profiles.data?.[0]?.id || ''
  return (
    <>
      <PageHead icon="chart" title="Health trends" lead="Readings recorded by clinics and on your reports. This page does not say whether they are good or bad; ask your doctor." />
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <ProfileSelect profiles={profiles.data ?? []} value={pid} onChange={setPick} />
          <div className="toolbar">
            <FormField id="ht-from" label="From" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
            <FormField id="ht-to" label="To" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
          </div>
          {pid && profiles.data?.find((p) => p.id === pid)?.records_open === false && <ClosedNote />}
          {pid && !(profiles.data?.find((p) => p.id === pid)?.records_open === false) && <Charts key={pid} path={`/me/patients/${pid}/health-trends?${new URLSearchParams([...(from ? [['date_from', from]] : []), ...(to ? [['date_to', to]] : [])])}`} />}
        </>
      )}
    </>
  )
}

function Charts({ path }: { path: string }) {
  const list = useLoad<Series[]>(path)
  if (list.error) return <Alert kind="error">{list.error}</Alert>
  if (!list.data) return <Loading />
  if (list.data.every((s) => s.points.length === 0)) return <EmptyState title="No readings yet" hint="Readings appear here after a clinic records them or a report with values is added." />
  return <TrendGrid series={list.data} />
}
