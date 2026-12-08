import { useState } from 'react'
import { ExternalLink } from 'lucide-react'
import Chat from '../components/Chat'
import ReviewQueue from '../components/ReviewQueue'
import DataUseCode from '../components/DataUseCode'
import AnswerFeedback from '../components/AnswerFeedback'
import { fileUrl } from '../lib/api'
import { useLive, useLiveData } from '../lib/live'

const PROMPTS = [
  { label: 'Find', short: "Site B's run today", q: "What do we know about Site B's experiment from today?" },
  { label: 'Compare', short: 'Site B against Site A', q: "How does it compare with Site A's run of the same treatment?" },
  { label: 'Check', short: 'anything that does not add up?', q: 'Is anything inconsistent or missing across the two sites?' },
  { label: 'Act', short: 'draft the Monday update', q: 'Draft the Monday lab update.' },
]

const TAU_PROMPTS = [
  { label: 'Protocol', short: 'heparin and shaking, per site', q: 'What heparin concentration and shaking time did each site use for seeding?' },
  { label: 'Cohort', short: 'confirmed PSP with PET and CSF', q: 'Who is in the cohort of neuropathology-confirmed PSP cases that have both a tau-PET scan and CSF proteomics?' },
  { label: 'Hits', short: 'rank the screen hits', q: 'Triage the screen hit list: which genes look most worth following up for PSP?' },
]

export default function Talk() {
  const { status } = useLive()
  const [files] = useLiveData('/files', [])
  const [last, setLast] = useState(null)
  const oc = status?.openclaw
  const byName = Object.fromEntries(files.map((f) => [f.filename, f]))
  const cited = (last?.sources || []).map((s) => byName[s]).filter(Boolean)

  return (
    <div>
      <p className="text-sm font-medium text-dapi">Step 4</p>
      <h1 className="h-step mt-1">Ask questions, and get answers you can check</h1>
      <p className="lede mt-3">
        The question helper looks things up through its approved tools, never from memory, and lists the files behind every
        number. Questions here go to the same OpenClaw helper the audience can watch in the shared session.
      </p>

      <div className="mt-7 grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <Chat prompts={status?.profile === 'tau' ? [...PROMPTS, ...TAU_PROMPTS] : PROMPTS} onReply={setLast}
          renderAfter={(m, question) => <AnswerFeedback question={question} answer={m.content} tools={(m.meta.tool_calls || []).map((t) => t.name)} sources={m.meta.sources || []} />} />

        <aside className="flex flex-col gap-7">
          <section>
            <h2 className="panel-title">Shared OpenClaw window</h2>
            {oc?.public_url ? (
              <>
                <p className="mt-1 text-sm text-ink-muted">Open it beside this page to watch the helper work, or ask your own question.</p>
                <a href={oc.public_url} target="_blank" rel="noreferrer" className="btn-quiet mt-3">Open the session <ExternalLink size={14} /></a>
              </>
            ) : (
              <p className="mt-1 text-sm text-ink-muted">
                {oc?.reachable ? `Connected to the ${oc.agent} helper. Set OPENCLAW_PUBLIC_URL to show the invite link here.`
                  : "OpenClaw isn't connected, so a built-in helper answers using the same tools. Connect it in the settings to use OpenClaw."}
              </p>
            )}
          </section>

          {status?.profile === 'tau' && <DataUseCode />}

          <section>
            <h2 className="panel-title">How it got that answer</h2>
            {!last && <p className="mt-1 text-sm text-ink-muted">The tools it used and the files it read appear here after each answer.</p>}
            {last?.tool_calls?.length > 0 && (
              <ol className="mt-2 flex flex-col gap-1.5">
                {last.tool_calls.map((t, i) => (
                  <li key={i} className="text-sm">
                    <code className="rounded bg-dapi-tint px-1.5 py-0.5 text-[12.5px] text-dapi-dark">{t.name}</code>
                    {Object.keys(t.args || {}).length > 0 && <span className="ml-2 text-xs text-ink-faint">{Object.entries(t.args).map(([k, v]) => `${k}: ${v}`).join(', ')}</span>}
                  </li>
                ))}
              </ol>
            )}
            {cited.length > 0 && (
              <ul className="mt-3 grid grid-cols-3 gap-2">
                {cited.map((f) => (
                  <li key={f.id}>
                    {f.kind === 'cell_image' || f.kind === 'plot'
                      ? <img src={fileUrl(f.id)} alt="" className="aspect-square w-full rounded-slide object-cover bg-scope" />
                      : <div className="aspect-square w-full rounded-slide bg-glass border border-rule" />}
                    <p className="mt-1 text-[11px] text-ink-muted truncate">{f.filename}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section>
            <h2 className="panel-title">Waiting for approval</h2>
            <div className="mt-2">
              <ReviewQueue kinds={['share_report']} compact emptyText="Ask for the Monday update; the draft waits here until someone approves it." />
            </div>
          </section>
        </aside>
      </div>
    </div>
  )
}
