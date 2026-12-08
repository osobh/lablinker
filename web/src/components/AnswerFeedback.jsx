import { useState } from 'react'
import { Check, ThumbsDown, ThumbsUp } from 'lucide-react'
import { sendFeedback } from '../lib/api'

// "Was this right?" under an answer. A person says yes or no and may say why; the reason is what lets a wrong answer
// become a test case later. The server records the signed-in name, so nothing about who you are is asked here.
export default function AnswerFeedback({ question, answer, tools = [], sources = [] }) {
  const [state, setState] = useState('ask')   // ask | note | sent
  const [verdict, setVerdict] = useState('')
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function send(v, text) {
    setBusy(true); setError('')
    try {
      await sendFeedback({ question, answer, tools, sources, verdict: v, note: text })
      setVerdict(v); setState('sent')
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  if (state === 'sent') {
    return <p className="mt-1 flex items-center gap-1.5 text-xs text-ink-faint"><Check size={12} /> Thanks, noted as {verdict === 'right' ? '"right"' : '"not right"'}.</p>
  }
  return (
    <div className="mt-1.5 text-xs text-ink-faint">
      <div className="flex items-center gap-2">
        <span>Was this right?</span>
        <button className="inline-flex items-center gap-1 rounded-full border border-rule px-2 py-0.5 hover:border-dapi hover:text-dapi disabled:opacity-50" disabled={busy} onClick={() => send('right', '')}><ThumbsUp size={11} /> Right</button>
        <button className="inline-flex items-center gap-1 rounded-full border border-rule px-2 py-0.5 hover:border-dapi hover:text-dapi disabled:opacity-50" disabled={busy} onClick={() => setState('note')}><ThumbsDown size={11} /> Not right</button>
      </div>
      {state === 'note' && (
        <form className="mt-2 flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); send('wrong', note.trim()) }}>
          <input value={note} onChange={(e) => setNote(e.target.value)} aria-label="What was wrong (optional)" placeholder="What was wrong? (optional)"
            className="flex-1 rounded-md border border-rule bg-glass px-2 py-1 text-xs placeholder:text-ink-faint" />
          <button className="btn-quiet" disabled={busy}>Send</button>
        </form>
      )}
      {error && <p role="alert" className="mt-1 text-red-700">{error}</p>}
    </div>
  )
}
