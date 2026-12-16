import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Button, Loading } from '../components/ui'
import { post } from '../lib/api'
import { useLoad } from '../lib/useLoad'

interface Profile { id: string; first_name: string; last_name: string | null; relationship: string }
interface Answer { for_name: string; replies: { topic: string; text: string; items: string[]; link: string | null }[] }

const TOPICS: [string, string][] = [['appointment', 'My appointments'], ['prescription', 'My prescriptions'], ['report', 'My reports'], ['bill', 'My bills']]
const LINKS: Record<string, string> = { '/my/appointments': 'See appointments', '/my/prescriptions': 'See prescriptions', '/my/reports': 'See reports', '/my/bills': 'See bills', '/book': 'Book an appointment' }

export function Assistant() {
  const profiles = useLoad<Profile[]>('/me/patients')
  const [pick, setPick] = useState('')
  const pid = pick || profiles.data?.[0]?.id || ''
  return (
    <>
      <h1>Assistant</h1>
      <Alert kind="info">In an emergency, call your local emergency number (112 in India) or go to the nearest hospital. This assistant cannot give medical advice.</Alert>
      {profiles.error && <Alert kind="error">{profiles.error}</Alert>}
      {profiles.loading && !profiles.data ? <Loading /> : (
        <>
          <label htmlFor="as-profile"><strong>Profile</strong></label><br />
          <select id="as-profile" value={pid} onChange={(e) => setPick(e.target.value)}>
            {profiles.data?.map((p) => <option key={p.id} value={p.id}>{p.first_name} {p.last_name ?? ''} {p.relationship === 'self' ? '(me)' : `(${p.relationship})`}</option>)}
          </select>
          {pid && <Ask key={pid} pid={pid} />}
        </>
      )}
    </>
  )
}

function Ask({ pid }: { pid: string }) {
  const path = `/me/patients/${pid}/assistant`
  const state = useLoad<{ typed_questions: boolean; reason: string | null }>(path)
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const ask = async (body: { topic: string } | { question: string }) => {
    setErr(''); setAnswer(null); setBusy(true)
    try { setAnswer(await post<Answer>(path, body)) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <section aria-label="Ask">
      <p>{TOPICS.map(([k, label]) => <span key={k}><Button variant="secondary" disabled={busy} onClick={() => ask({ topic: k })}>{label}</Button>{' '}</span>)}</p>
      <form onSubmit={(e) => { e.preventDefault(); ask({ question: question.trim() }) }}>
        <label htmlFor="as-question">Or type your question</label><br />
        <input id="as-question" style={{ width: '100%', maxWidth: 480 }} maxLength={500} value={question} disabled={!state.data?.typed_questions} onChange={(e) => setQuestion(e.target.value)} />{' '}
        <Button type="submit" disabled={busy || !state.data?.typed_questions || question.trim().length < 2}>{busy ? 'Looking…' : 'Ask'}</Button>
      </form>
      <p><small>{state.data?.reason ?? (state.data ? 'Your question is sent to an AI service (OpenAI) only to work out its topic. The answer comes from MediFlow. Do not include more than you need to.' : '')}</small></p>
      {(err || state.error) && <Alert kind="error">{err || state.error}</Alert>}
      {answer && (
        <div aria-live="polite">
          <h2>For {answer.for_name}</h2>
          {answer.replies.map((r) => (
            <div key={r.topic}>
              <p>{r.topic === 'urgent' ? <strong>{r.text}</strong> : r.text}</p>
              {r.items.length > 0 && <ul>{r.items.map((i, n) => <li key={n}>{i}</li>)}</ul>}
              {r.link && <p><Link to={r.link}>{LINKS[r.link]}</Link></p>}
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
