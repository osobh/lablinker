import { useState } from 'react'
import { Check, X } from 'lucide-react'
import { post } from '../lib/api'
import { useLive, useLiveData } from '../lib/live'
import { AGENT_NAMES } from './ActivityTray'

const SEVERITY = {
  critical: { label: 'Private', cls: 'bg-alert-tint text-alert' },
  warning: { label: 'Please check', cls: 'bg-flag-tint text-flag' },
  info: { label: 'Suggestion', cls: 'bg-dapi-tint text-dapi-dark' },
}
const ORDER = { critical: 0, warning: 1, info: 2 }

function FlagItem({ flag }) {
  const { actor, loginRequired } = useLive()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [code, setCode] = useState(null)
  const sev = SEVERITY[flag.severity] || SEVERITY.info

  async function decide(decision) {
    setBusy(true); setError('')
    try { await post(`/flags/${flag.id}/decision`, { decision, actor: actor || 'scientist' }) }
    catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }

  async function mintCode(decision) {
    setError('')
    try { setCode(await post(`/flags/${flag.id}/approval-code`, { decision })) } catch (e) { setError(e.message) }
  }

  return (
    <li className="arrive rounded-md border border-rule bg-slide p-3.5">
      <div className="flex items-center gap-2">
        <span className={`pill ${sev.cls}`}>{sev.label}</span>
        <span className="text-xs text-ink-faint">from {AGENT_NAMES[flag.agent] || flag.agent}</span>
      </div>
      <h4 className="mt-2 text-sm font-semibold leading-snug">{flag.title}</h4>
      <p className="mt-1 text-[13px] leading-relaxed text-ink-muted">{flag.detail}</p>
      <p className="mt-2 text-[13px]"><span className="text-ink-faint">Proposed fix: </span>{flag.proposal?.summary}</p>
      <div className="mt-3 flex items-center gap-2">
        <button className="btn-approve" disabled={busy} onClick={() => decide('approve')}><Check size={14} /> Approve</button>
        <button className="btn-reject" disabled={busy} onClick={() => decide('reject')}><X size={14} /> Reject</button>
        {loginRequired && (
          <button className="text-xs underline text-ink-muted hover:text-ink" disabled={busy} onClick={() => mintCode('approve')}
            title="One-time code: paste it in chat so the agent can pass on your approval. The server records your name.">Chat code</button>
        )}
        {error && <span className="text-xs text-alert">{error}</span>}
      </div>
      {code && (
        <p className="mt-2 text-xs text-ink-muted">Paste in chat to approve this item: <code className="rounded bg-paper px-1.5 py-0.5 text-sm font-semibold text-ink">{code.code}</code>
          {' '}(one use, {code.expires_in_minutes} min)</p>
      )}
    </li>
  )
}

export default function ReviewQueue({ kinds, emptyText = 'Nothing waiting for review.', compact = false }) {
  const [flags] = useLiveData('/flags', [])
  const visible = kinds ? flags.filter((f) => kinds.includes(f.kind)) : flags
  const open = visible.filter((f) => f.status === 'open').sort((a, b) => (ORDER[a.severity] ?? 3) - (ORDER[b.severity] ?? 3))
  const decided = visible.filter((f) => f.status !== 'open').reverse()

  return (
    <div className="flex flex-col gap-3">
      {open.length === 0 && <p className="text-sm text-ink-muted">{emptyText}</p>}
      <ul className="flex flex-col gap-2.5">{open.map((f) => <FlagItem key={f.id} flag={f} />)}</ul>
      {decided.length > 0 && !compact && (
        <details className="text-sm">
          <summary className="cursor-pointer text-ink-muted">{decided.length} decided</summary>
          <ul className="mt-2 flex flex-col gap-1.5">
            {decided.map((f) => (
              <li key={f.id} className="flex items-start gap-2 text-[13px]">
                <span className={`mt-0.5 ${f.status === 'approved' ? 'text-gfp' : 'text-ink-faint'}`}>
                  {f.status === 'approved' ? <Check size={14} /> : <X size={14} />}
                </span>
                <span className="text-ink-soft">{f.title}<span className="text-ink-faint">, {f.status} by {f.decided_by}</span></span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}
