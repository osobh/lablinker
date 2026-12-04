import { Ban, Check, KeyRound } from 'lucide-react'
import { useLive, useLiveData } from '../lib/live'

function AgentRow({ a }) {
  return (
    <li className="grid gap-5 py-5 border-b border-rule last:border-0 lg:grid-cols-[1.25fr_1fr_1fr_0.9fr]">
      <div>
        <h3 className="font-semibold">{a.name}</h3>
        <p className="mt-1 text-sm text-ink-muted leading-relaxed">{a.job}</p>
        <p className="mt-2 text-xs text-ink-faint">Starts when: {a.trigger.charAt(0).toLowerCase() + a.trigger.slice(1)}. Powered by: {a.model}.</p>
      </div>
      <div>
        <h4 className="text-xs font-medium text-ink-faint">Its tools</h4>
        <p className="mt-1.5 text-sm"><code className="rounded bg-dapi-tint px-1.5 py-0.5 text-[12.5px] text-dapi-dark">{a.skills.join(', ')}</code></p>
        <p className="mt-1.5 text-sm text-ink-muted">{a.tools.join(', ')}</p>
      </div>
      <div>
        <h4 className="text-xs font-medium text-ink-faint">What it can and can't do</h4>
        <ul className="mt-1.5 flex flex-col gap-1 text-sm">
          {a.can.map((c) => <li key={c} className="flex gap-1.5"><Check size={14} className="mt-0.5 shrink-0 text-gfp" />{c}</li>)}
          {a.cannot.map((c) => <li key={c} className="flex gap-1.5 text-ink-muted"><Ban size={14} className="mt-0.5 shrink-0 text-alert" />{c}</li>)}
        </ul>
      </div>
      <div>
        <h4 className="text-xs font-medium text-ink-faint">Needs a person to approve</h4>
        {a.approvals.length ? (
          <ul className="mt-1.5 flex flex-col gap-1 text-sm">
            {a.approvals.map((p) => <li key={p} className="flex gap-1.5"><KeyRound size={14} className="mt-0.5 shrink-0 text-flag" />{p}</li>)}
          </ul>
        ) : <p className="mt-1.5 text-sm text-ink-muted">Nothing: it only reads and reports</p>}
      </div>
    </li>
  )
}

export default function Agents() {
  const [agents] = useLiveData('/agents', [])
  const { status } = useLive()
  const oc = status?.openclaw
  const pipeline = agents.filter((a) => a.runs_in !== 'OpenClaw')
  const claws = agents.filter((a) => a.runs_in === 'OpenClaw')

  return (
    <div className="max-w-6xl">
      <p className="text-sm font-medium text-dapi">Step 3</p>
      <h1 className="h-step mt-1">Six helpers, each with one narrow job and firm limits</h1>
      <p className="lede mt-3">
        You just watched four of them work. Every helper gets to the data through the same approved tools and the same
        checks, so a limit set once applies to all of them, including the ones that answer your questions.
      </p>

      <section className="mt-8">
        <h2 className="text-lg font-semibold">Working on every upload</h2>
        <p className="mt-1 text-sm text-ink-muted">Each one decides when to run its step. The actual reading and checking is done by fixed tools that give the same answer every time. If a helper stalls, the built-in tools finish the step and the log says so.</p>
        <ul className="mt-2">{pipeline.map((a) => <AgentRow key={a.id} a={a} />)}</ul>
      </section>

      <section className="mt-10">
        <h2 className="text-lg font-semibold">Answering questions, through OpenClaw</h2>
        <p className="mt-1 text-sm text-ink-muted">These two think and plan with an AI model, but every number they say comes from an approved tool, with the source files listed.</p>
        <ul className="mt-2">{claws.map((a) => <AgentRow key={a.id} a={a} />)}</ul>
      </section>

      <section className="mt-10 max-w-3xl">
        <h2 className="text-lg font-semibold">How they are kept in check</h2>
        <ol className="mt-3 flex flex-col gap-3 text-sm text-ink-soft">
          <li><span className="font-medium text-ink">Each has a job description.</span> A short plain-English rulebook plus a small script that talks to Lab Linker. That is all the helper can use.</li>
          <li><span className="font-medium text-ink">Only one door to the data.</span> Every helper goes through the same approved tools, and every answer lists where it came from.</li>
          <li><span className="font-medium text-ink">People decide.</span> A helper can suggest. It cannot approve. To approve in chat, a person gets a one-time code from the screen and passes it on, so a helper can never approve by itself.</li>
          <li><span className="font-medium text-ink">The checks live in the app, not in the AI.</span> The rules, approvals and the activity log are part of Lab Linker, so a helper can't talk its way past them.</li>
        </ol>
        <p className="mt-4 text-sm">
          OpenClaw status:{' '}
          <span className={oc?.reachable ? 'text-gfp-dark font-medium' : 'text-ink-muted'}>
            {oc?.reachable ? 'connected' : oc?.configured ? 'set up but not answering' : 'not connected; a built-in helper answers using the same tools'}
          </span>
        </p>
      </section>
    </div>
  )
}
