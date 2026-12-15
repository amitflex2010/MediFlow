import { Alert, Loading, Table } from '../components/ui'
import { useLoad } from '../lib/useLoad'

interface Ev { id: string; created_at: string; action: string; resource_type: string; resource_id: string | null; actor_user_id: string | null }

export function Audit() {
  const { data, error, loading } = useLoad<Ev[]>('/audit-events?limit=200')
  return (
    <>
      <h1>Audit log</h1>
      {error && <Alert kind="error">{error}</Alert>}
      {loading ? <Loading /> : (
        <Table rows={data ?? []} rowKey={(e) => e.id} empty="No events yet" columns={[
          { header: 'When', cell: (e) => new Date(e.created_at).toLocaleString() },
          { header: 'Action', cell: (e) => e.action },
          { header: 'Resource', cell: (e) => `${e.resource_type} ${e.resource_id?.slice(0, 8) ?? ''}` },
          { header: 'Actor', cell: (e) => e.actor_user_id?.slice(0, 8) ?? 'system' },
        ]} />
      )}
    </>
  )
}
