import { CheckCircle2, Circle, Loader2 } from 'lucide-react'
import { useLive } from '../lib/live'

const PIPELINE = [
  { id: 'intake', name: 'Intake helper', does: 'Files originals away, sorts, checks privacy' },
  { id: 'extraction', name: 'Reading helper', does: 'Right tool for each file type' },
  { id: 'linking', name: 'Connecting helper', does: 'Connects facts to experiments' },
  { id: 'quality', name: 'Checking helper', does: 'Checks against the rulebook' },
]

// Shows the four pipeline agents working through the latest upload, live.
export default function AgentTimeline({ row = false }) {
  const { events } = useLive()
  const start = events.map((e) => e.type).lastIndexOf('batch.started')
  const batch = start >= 0 ? events.slice(start) : []
  const finished = batch.some((e) => e.type === 'batch.finished')
  const active = [...batch].reverse().find((e) => e.agent && PIPELINE.some((p) => p.id === e.agent))?.agent

  if (row) {
    return (
      <ol className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {PIPELINE.map((agent, i) => {
          const mine = batch.filter((e) => e.agent === agent.id && e.message)
          const idx = PIPELINE.findIndex((p) => p.id === active)
          const state = !batch.length ? 'idle' : finished || i < idx ? 'done' : i === idx ? 'working' : 'waiting'
          return (
            <li key={agent.id} className={`rounded-md border bg-slide p-3 ${state === 'working' ? 'border-dapi' : 'border-rule'}`}>
              <div className="flex items-center gap-2">
                {state === 'done' ? <CheckCircle2 size={17} className="text-gfp" />
                  : state === 'working' ? <Loader2 size={17} className="text-dapi motion-safe:animate-spin" />
                  : <Circle size={17} className="text-ink-faint" />}
                <h4 className={`text-sm font-semibold ${state === 'waiting' || state === 'idle' ? 'text-ink-muted' : ''}`}>{agent.name}</h4>
              </div>
              <p className="mt-0.5 text-xs text-ink-faint">{agent.does}</p>
              <ul className="mt-2 flex flex-col gap-1 min-h-[3.75rem]">
                {mine.slice(-3).map((e) => <li key={e.id} className="arrive rounded px-1 -mx-1 text-[12.5px] leading-snug text-ink-muted line-clamp-2">{e.message}</li>)}
              </ul>
            </li>
          )
        })}
      </ol>
    )
  }

  return (
    <ol className="flex flex-col">
      {PIPELINE.map((agent, i) => {
        const mine = batch.filter((e) => e.agent === agent.id && e.message)
        const idx = PIPELINE.findIndex((p) => p.id === active)
        const state = !batch.length ? 'idle' : finished || i < idx ? 'done' : i === idx ? 'working' : 'waiting'
        return (
          <li key={agent.id} className="relative flex gap-3 pb-5 last:pb-0">
            {i < PIPELINE.length - 1 && <span className="absolute left-[9px] top-6 bottom-0 w-px bg-rule" aria-hidden="true" />}
            <span className="mt-0.5 shrink-0 bg-glass">
              {state === 'done' ? <CheckCircle2 size={19} className="text-gfp" />
                : state === 'working' ? <Loader2 size={19} className="text-dapi motion-safe:animate-spin" />
                : <Circle size={19} className="text-ink-faint" />}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex items-baseline gap-2">
                <h4 className={`text-sm font-semibold ${state === 'waiting' || state === 'idle' ? 'text-ink-muted' : ''}`}>{agent.name}</h4>
                <span className="text-xs text-ink-faint truncate">{agent.does}</span>
              </div>
              {mine.length > 0 && (
                <ul className="mt-1.5 flex flex-col gap-1">
                  {mine.slice(-5).map((e) => (
                    <li key={e.id} className="arrive rounded px-1 -mx-1 text-[13px] leading-snug text-ink-muted">{e.message}</li>
                  ))}
                  {mine.length > 5 && <li className="text-xs text-ink-faint">and {mine.length - 5} earlier steps</li>}
                </ul>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
