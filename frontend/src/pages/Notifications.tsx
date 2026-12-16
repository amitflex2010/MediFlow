import { useState } from 'react'
import { Link } from 'react-router-dom'
import { PageHead } from '../components/portal'
import { Alert, Button, EmptyState, Loading } from '../components/ui'
import { post, put } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Item { id: string; subject: string; body: string; link: string | null; created_at: string; read: boolean }

/** The signed-in person's in-app messages and their email choice. */
export function Notifications() {
  const list = useLoad<Item[]>('/me/notifications')
  const prefs = useLoad<{ email_enabled: boolean }>('/me/notification-preferences')
  const [err, setErr] = useState('')
  const run = async (fn: () => Promise<unknown>) => {
    setErr('')
    try {
      await fn(); list.reload(); prefs.reload()
      window.dispatchEvent(new Event('notifications-changed'))
    } catch (x) { setErr((x as Error).message) }
  }
  const unread = list.data?.some((n) => !n.read)

  return (
    <>
      <PageHead icon="bell" title="Notifications">
        {unread && <Button variant="secondary" onClick={() => run(() => post('/me/notifications/read', {}))}>Mark all as read</Button>}
      </PageHead>
      {(err || list.error || prefs.error) && <Alert kind="error">{err || list.error || prefs.error}</Alert>}
      {prefs.data && (
        <p><label><input type="checkbox" checked={prefs.data.email_enabled} onChange={(e) => run(() => put('/me/notification-preferences', { email_enabled: e.target.checked }))} /> Also send these to my email</label></p>
      )}
      {list.loading && !list.data ? <Loading /> : list.data?.length === 0 && <EmptyState title="No notifications yet" />}
      {list.data?.map((n) => (
        <section key={n.id} className={`card notice${n.read ? '' : ' unread'}`} aria-label={n.subject} style={{ marginBottom: '.75rem' }}>
          <h2 style={{ fontSize: '1.05rem', margin: 0 }}>{n.subject}{!n.read && <> <span className="pill info">new</span></>}</h2>
          <p>{n.body}</p>
          <p>
            <small>{new Date(n.created_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}</small>
            {n.link && <> · <Link to={n.link}>Open</Link></>}
            {!n.read && <> · <Button variant="secondary" onClick={() => run(() => post(`/me/notifications/read?id=${n.id}`, {}))}>Mark as read</Button></>}
          </p>
        </section>
      ))}
    </>
  )
}
