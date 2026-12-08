import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { ArrowUp, Loader2 } from 'lucide-react'
import { post } from '../lib/api'
import { useLive } from '../lib/live'
import { AGENT_NAMES } from './ActivityTray'

const session = `s${Math.random().toString(36).slice(2, 9)}`

// Both notes come from the server, not from the agent's wording: what it could not check, and what is not shared yet.
function AnswerCheck({ meta }) {
  return (
    <>
      {meta.verified === false && (
        <p role="alert" className="mt-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-[13px] text-amber-900">
          <strong>Not verified.</strong> This answer contains something I could not find in the records
          {meta.unverified?.length ? `: ${meta.unverified.join(', ')}` : ''}. Check it before you use it.
        </p>
      )}
      {meta.notices?.map((n) => (
        <p key={n} className="mt-2 rounded-md border border-slate-300 bg-slate-50 px-3 py-2 text-[13px] text-ink">{n}</p>
      ))}
    </>
  )
}

export default function Chat({ prompts = [], onReply, renderAfter, placeholder = 'Ask about the data' }) {
  const { actor } = useLive()
  const [messages, setMessages] = useState([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef(null)

  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }) }, [messages, busy])

  async function send(content) {
    const q = content.trim()
    if (!q || busy) return
    const next = [...messages, { role: 'user', content: q, who: actor }]
    setMessages(next); setText(''); setBusy(true)
    try {
      const reply = await post('/chat', {
        messages: next.map(({ role, content }) => ({ role, content })), session, actor,
      })
      const msg = { role: 'assistant', content: reply.content, meta: reply }
      setMessages((m) => [...m, msg])
      onReply?.(reply)
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', content: `The request failed: ${e.message}. Check that the API is running, then try again.`, meta: { error: true } }])
    } finally { setBusy(false) }
  }

  return (
    <div className="flex flex-col rounded-[10px] border border-rule bg-slide min-h-[560px]">
      <div className="flex-1 overflow-y-auto p-5 flex flex-col gap-5 max-h-[620px]">
        {messages.length === 0 && (
          <div className="m-auto max-w-md text-center">
            <p className="font-medium">Ask the research assistant anything about the two sites.</p>
            <p className="mt-1 text-sm text-ink-muted">Or start with one of the questions below. Each one shows a different thing the helpers can do.</p>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={m.role === 'user' ? 'self-end max-w-[80%]' : 'self-start max-w-[92%]'}>
            {m.role === 'user' ? (
              <div className="rounded-lg bg-ink px-3.5 py-2 text-[14px] text-white">{m.content}</div>
            ) : (
              <div>
                <div className="md text-[14px] leading-relaxed text-ink"><ReactMarkdown>{m.content}</ReactMarkdown></div>
                {m.meta && <AnswerCheck meta={m.meta} />}
                {m.meta && !m.meta.error && (
                  <p className="mt-2 text-xs text-ink-faint">
                    {AGENT_NAMES[m.meta.agent] || m.meta.agent}
                    {m.meta.mode === 'openclaw' ? ', via OpenClaw' : ', local mode'}
                    {m.meta.tool_calls?.length ? `, used ${m.meta.tool_calls.map((t) => t.name).join(' then ')}` : ''}
                    {m.meta.verified === true ? ', figures found in the records' : ''}
                  </p>
                )}
                {renderAfter && m.meta && !m.meta.error && renderAfter(m, messages[i - 1]?.content || '')}
              </div>
            )}
          </div>
        ))}
        {busy && <div className="self-start flex items-center gap-2 text-sm text-ink-muted"><Loader2 size={15} className="animate-spin" /> Working with the data</div>}
        <div ref={end} />
      </div>
      {prompts.length > 0 && (
        <div className="flex flex-wrap gap-2 border-t border-rule px-4 pt-3">
          {prompts.map((p) => (
            <button key={p.q} disabled={busy} onClick={() => send(p.q)}
              className="rounded-full border border-rule px-3 py-1 text-[13px] text-ink-soft hover:border-dapi hover:text-dapi disabled:opacity-50"
              title={p.q}>
              <span className="font-medium">{p.label}:</span> {p.short}
            </button>
          ))}
        </div>
      )}
      <form onSubmit={(e) => { e.preventDefault(); send(text) }} className="flex items-center gap-2 p-3">
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder}
          className="flex-1 rounded-md border border-rule bg-glass px-3 py-2 text-sm placeholder:text-ink-faint" aria-label="Message" />
        <button className="btn-primary px-3" disabled={busy || !text.trim()} aria-label="Send"><ArrowUp size={16} /></button>
      </form>
    </div>
  )
}
