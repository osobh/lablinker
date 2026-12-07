import { useEffect, useState } from 'react'
import { KeyRound } from 'lucide-react'
import { createDataUseCode } from '../lib/api'

// Some files (for example the clinical export) are shared only with people who hold a data-use agreement.
// The helper cannot know who is asking, so a person with the agreement makes a one-time code here and pastes it in chat.
// The code lives in this component's memory only: it is not saved in the browser, and it is gone when the page closes.
export default function DataUseCode() {
  const [grant, setGrant] = useState(null)   // { code, for, expiresAt }
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [now, setNow] = useState(Date.now())

  useEffect(() => {
    if (!grant) return undefined
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [grant])

  const left = grant ? Math.max(0, Math.round((grant.expiresAt - now) / 1000)) : 0
  const expired = grant && left === 0

  async function create() {
    setBusy(true); setError('')
    try {
      const r = await createDataUseCode()
      setGrant({ code: r.code, for: r.for, expiresAt: Date.now() + r.expires_in_minutes * 60 * 1000 })
    } catch (e) {
      setGrant(null); setError(e.message)
    } finally { setBusy(false) }
  }

  return (
    <section>
      <h2 className="panel-title">Let the helper use restricted data</h2>
      <p className="mt-1 text-sm text-ink-muted">
        Some files are shared only with people who hold a data-use agreement. If you do, make a code and paste it in the chat. It works once, for ten minutes, and the helper then acts as you for that one request.
      </p>
      <button className="btn-quiet mt-3" disabled={busy} onClick={create}><KeyRound size={14} /> {grant ? 'Make a new code' : 'Create a data-use code'}</button>
      {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
      {grant && (
        <p className="mt-3 text-sm text-ink-muted">
          Code for {grant.for}: <code className={`rounded bg-paper px-1.5 py-0.5 text-base font-semibold ${expired ? 'text-ink-faint line-through' : 'text-ink'}`}>{grant.code}</code>
          <span className="ml-2 text-xs text-ink-faint">
            {expired ? 'expired, make a new one' : `one use, ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')} left`}
          </span>
        </p>
      )}
    </section>
  )
}
