import { useState } from 'react'
import { ChevronDown, ChevronUp } from 'lucide-react'
import { useLive } from '../lib/live'

export const AGENT_NAMES = {
  intake: 'Intake helper', extraction: 'Reading helper', linking: 'Connecting helper', quality: 'Checking helper',
  research: 'Question helper', analysis: 'Re-run helper',
}

function Dot({ ok, label }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className={`h-2 w-2 rounded-full ${ok ? 'bg-gfp' : 'bg-ink-faint'}`} aria-hidden="true" />
      {label}
    </span>
  )
}

const HIDDEN = new Set(['audit', 'tool.call'])

export function describe(evt) {
  const who = evt.agent ? AGENT_NAMES[evt.agent] || evt.agent : evt.data?.actor || 'System'
  return { who, what: evt.message }
}

const time = (ts) => new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })

export default function ActivityTray() {
  const { events, status, connected } = useLive()
  const oc = status?.openclaw
  const [open, setOpen] = useState(false)
  const visible = events.filter((e) => !HIDDEN.has(e.type) && e.message)
  const last = visible[visible.length - 1]

  return (
    <aside className="fixed bottom-0 inset-x-0 z-20 border-t border-rule bg-slide/95 backdrop-blur" aria-label="Agent activity">
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full h-11 px-5 flex items-center gap-3 text-left"
        aria-expanded={open}
      >
        <span className="relative flex h-2 w-2" aria-hidden="true">
          <span className="absolute inline-flex h-full w-full rounded-full bg-gfp opacity-60 motion-safe:animate-ping" />
          <span className="relative inline-flex h-2 w-2 rounded-full bg-gfp" />
        </span>
        <span className="text-sm font-medium">Agent activity</span>
        {last && (
          <span key={last.id} className="truncate text-sm text-ink-muted arrive rounded px-1">
            {describe(last).who}: {last.message}
          </span>
        )}
        <span className="ml-auto hidden md:flex items-center gap-4 shrink-0 text-xs text-ink-muted">
          <Dot ok={connected} label={connected ? 'Live' : 'Connecting'} />
          <Dot ok={oc?.reachable} label={oc?.reachable ? 'OpenClaw connected' : oc?.configured ? 'OpenClaw unreachable' : 'OpenClaw: built-in helper'} />
          {status && (
            <span>
              {status.experiments} {status.experiments === 1 ? 'experiment' : 'experiments'}, {status.nodes} items mapped, {status.open_flags} waiting for a person
            </span>
          )}
        </span>
        <span className="text-ink-muted">{open ? <ChevronDown size={16} /> : <ChevronUp size={16} />}</span>
      </button>
      {open && (
        <ol className="max-h-72 overflow-y-auto px-5 pb-4 flex flex-col gap-1">
          {[...visible].reverse().slice(0, 150).map((e) => {
            const d = describe(e)
            return (
              <li key={e.id} className="grid grid-cols-[5.5rem_10rem_1fr] gap-3 text-sm py-1 border-b border-rule/60 last:border-0">
                <span className="text-ink-faint">{time(e.ts)}</span>
                <span className="font-medium text-ink-soft truncate">{d.who}</span>
                <span className="text-ink-muted">{d.what}</span>
              </li>
            )
          })}
        </ol>
      )}
    </aside>
  )
}
