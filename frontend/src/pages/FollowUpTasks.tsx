import { useState } from 'react'
import { useClinic } from '../components/ClinicSelect'
import { Alert, Button, Loading, Table } from '../components/ui'
import { post } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Task { id: string; due_date: string; note: string; patient_name: string; status: 'open' | 'done' }

export function FollowUpTasks() {
  const { clinicId, select, error } = useClinic()
  const list = useLoad<Task[]>(`/clinics/${clinicId}/follow-up-tasks`, !!clinicId)
  const [err, setErr] = useState('')
  const done = async (id: string) => { setErr(''); try { await post(`/clinics/${clinicId}/follow-up-tasks/${id}/done`); list.reload() } catch (e) { setErr((e as Error).message) } }
  return (
    <>
      <h1>Follow-up tasks</h1>
      {select}
      {(err || error || list.error) && <Alert kind="error">{err || error || list.error}</Alert>}
      {list.loading && !list.data ? <Loading /> : (
        <Table rows={list.data ?? []} rowKey={(t) => t.id} empty="No follow-up tasks" columns={[
          { header: 'Due', cell: (t) => new Date(`${t.due_date}T00:00:00`).toLocaleDateString([], { dateStyle: 'medium' }) },
          { header: 'Patient', cell: (t) => t.patient_name },
          { header: 'What to do', cell: (t) => t.note },
          { header: 'Status', cell: (t) => (t.status === 'open' ? 'Open' : 'Done') },
          { header: 'Actions', cell: (t) => (t.status === 'open' ? <Button variant="secondary" aria-label={`Mark done: ${t.note}`} onClick={() => done(t.id)}>Mark done</Button> : null) },
        ]} />
      )}
    </>
  )
}
