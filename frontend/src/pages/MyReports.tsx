import { useState } from 'react'
import { ClosedNote } from '../components/ClosedNote'
import { CATEGORIES, ReportCard, ReportUpload, Select, type Report } from '../components/Reports'
import { Card, PageHead } from '../components/portal'
import { ProfileSelect } from '../components/ProfileSelect'
import { Alert, EmptyState, FormField, Loading, Table } from '../components/ui'
import { useLoad } from '../lib/useLoad'

interface Profile { id: string; first_name: string; last_name: string | null; relationship: string; records_open?: boolean }
interface Order { id: string; reference: string; status: string; clinic_name: string; doctor_name: string; tests: string[]; created_at: string }
interface Clinic { id: string; name: string }

/** The patient's tests and reports, per profile, and upload of reports from elsewhere. */
export function MyReports() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [pick, setPick] = useState('')
  const pid = pick || profiles.data?.[0]?.id || ''
  return (
    <>
      <PageHead icon="file" title="My reports" lead="Test results from your clinics, and documents you upload." />
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <ProfileSelect legend="Profile" profiles={profiles.data ?? []} value={pid} onChange={setPick} />
          {pid && (profiles.data?.find((p) => p.id === pid)?.records_open === false ? <ClosedNote /> : <ForProfile key={pid} pid={pid} />)}
        </>
      )}
    </>
  )
}

function ForProfile({ pid }: { pid: string }) {
  const clinics = useLoad<Clinic[]>(`/me/patients/${pid}/clinics`).data
  const orders = useLoad<Order[]>(`/me/patients/${pid}/lab-orders`)
  const reports = useLoad<Report[]>(`/me/patients/${pid}/reports`)
  const [pick, setPick] = useState('')
  const clinicId = pick || clinics?.[0]?.id || ''
  const [category, setCategory] = useState('lab_report')
  const [description, setDescription] = useState('')
  return (
    <>
      {(orders.error || reports.error) && <Alert kind="error">{orders.error || reports.error}</Alert>}
      <Card title="Tests ordered" icon="flask">
      <Table rows={orders.data ?? []} rowKey={(o) => o.id} empty="No tests ordered" columns={[
        { header: 'Date', cell: (o) => new Date(o.created_at).toLocaleDateString([], { dateStyle: 'medium' }) },
        { header: 'Reference', cell: (o) => o.reference },
        { header: 'Tests', cell: (o) => o.tests.join(', ') },
        { header: 'Doctor / clinic', cell: (o) => `${o.doctor_name}, ${o.clinic_name}` },
        { header: 'Status', cell: (o) => o.status },
      ]} />
      </Card>
      <div style={{ height: '1rem' }} />
      <Card title="Upload a document" icon="upload">
      {clinics?.length === 0 ? <p>Book an appointment first: reports are shared with a clinic you are registered at.</p> : (
        <ReportUpload path={`/me/patients/${pid}/reports`} idPrefix="mine" extra={{ clinic_id: clinicId, category, description }} onDone={() => { setDescription(''); reports.reload() }} choices={(
          <>
          <Select id="mine-clinic" label="Share with" value={clinicId} onChange={setPick}>{clinics?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select>
          <Select id="mine-category" label="Category" value={category} onChange={setCategory}>{CATEGORIES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
          <FormField id="mine-desc" label="Description (optional)" maxLength={1000} value={description} onChange={(e) => setDescription(e.target.value)} />
          </>
        )} />
      )}
      </Card>
      <h2>Reports</h2>
      {reports.data?.length === 0 && <EmptyState title="No reports yet" />}
      {reports.data?.map((r) => <ReportCard key={r.id} report={r} onChange={reports.reload} />)}
    </>
  )
}
