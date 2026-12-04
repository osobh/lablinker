import { useEffect, useMemo, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { CheckCircle2, Loader2, ShieldCheck } from 'lucide-react'
import Slide from '../components/Slide'
import Graph from '../components/Graph'
import ReviewQueue from '../components/ReviewQueue'
import { get, post } from '../lib/api'
import { useLive, useLiveData } from '../lib/live'

function useDebounced(value, ms) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}

export default function Collaborate() {
  const { actor, events, version } = useLive()
  const [files] = useLiveData('/files', [])
  const [jobs] = useLiveData('/jobs', [])
  const [audit] = useLiveData('/audit?limit=60', [])
  const [factor, setFactor] = useState(2.5)
  const preview = useDebounced(factor, 180)
  const [previewCount, setPreviewCount] = useState(null)
  const [starting, setStarting] = useState(false)
  const [comparison, setComparison] = useState(null)

  const sample = files.find((f) => f.filename === 'B_tx_1.png') || files.find((f) => f.kind === 'cell_image')
  const job = jobs[0]
  const running = job && ['queued', 'running'].includes(job.status)
  const jobEvents = job ? events.filter((e) => e.data?.job_id === job.id) : []

  useEffect(() => {
    if (!sample) return
    get(`/files/${sample.id}/cells?factor=${preview}`).then((d) => setPreviewCount(d.cell_count))
  }, [sample?.id, preview])

  useEffect(() => {
    if (job?.status === 'done' && job.dataset_id) get(`/compare?dataset_id=${job.dataset_id}`).then(setComparison)
    else setComparison(null)
  }, [job?.status, job?.dataset_id, version])

  const chart = useMemo(() => (job?.result?.groups || []).map((g) => ({
    name: `${g.experiment.includes('-A-') ? 'Site A' : 'Site B'} ${g.condition}`,
    'Original count': g.original_mean, 'Strict recount': g.strict_mean,
  })), [job])

  async function run() {
    setStarting(true)
    try { await post('/jobs/recount', { threshold_factor: factor, requested_by: actor }) } finally { setStarting(false) }
  }

  const relevantAudit = audit
    .filter((a) => ['approved', 'rejected', 'requested job'].includes(a.action) || (a.action === 'raised flag' && a.target.includes('dataset')))
    .slice(0, 10)

  return (
    <div>
      <p className="text-sm font-medium text-dapi">Step 5</p>
      <h1 className="h-step mt-1">Re-run a calculation safely, without touching the originals</h1>
      <p className="lede mt-3">
        A scientist wonders whether faint cells are throwing off the counts. The re-run helper counts again in a separate
        safe workspace and hands back a new set of results, linked to the pictures it came from. A second person checks
        them before they count.
      </p>

      <div className="mt-8 grid gap-8 lg:grid-cols-[360px_minmax(0,1fr)]">
        <section>
          <h2 className="panel-title">Try a stricter count on one picture</h2>
          <div className="mt-3"><Slide file={sample} factor={preview} play={false} label={`cells kept at x${preview.toFixed(1)}`} /></div>
          <label className="mt-4 block">
            <span className="flex items-baseline justify-between text-sm">
              <span>Threshold</span>
              <span className="tabular-nums text-ink-muted">x{factor.toFixed(1)}{previewCount != null ? `, ${previewCount} cells` : ''}</span>
            </span>
            <input type="range" min="1" max="3.5" step="0.1" value={factor} onChange={(e) => setFactor(parseFloat(e.target.value))}
              className="mt-2 w-full accent-[#2F4BD8]" />
            <span className="flex justify-between text-xs text-ink-faint"><span>Count every cell</span><span>Only bright cells</span></span>
          </label>
          <p className="mt-3 text-xs text-ink-faint">This preview changes nothing. Nothing is saved until you run the re-count.</p>
        </section>

        <section className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <button className="btn-primary" onClick={run} disabled={starting || running}>
              {running ? <Loader2 size={16} className="animate-spin" /> : <ShieldCheck size={16} />}
              {running ? 'Re-count running in a safe workspace' : `Re-count every approved picture at x${factor.toFixed(1)}`}
            </button>
            <span className="text-sm text-ink-muted">Or ask in step 4: "Recount the cells with a stricter threshold and compare the two sites again."</span>
          </div>

          {job && (
            <div className="mt-5 grid gap-6 xl:grid-cols-[minmax(0,1fr)_300px]">
              <div className="min-w-0">
                <ol className="flex flex-col gap-1.5 text-sm">
                  {jobEvents.map((e) => (
                    <li key={e.id} className="arrive flex gap-2 rounded px-1 -mx-1">
                      {e.type === 'dataset.new' ? <CheckCircle2 size={15} className="mt-0.5 text-gfp shrink-0" /> : <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-ink-faint" />}
                      <span className={e.type === 'dataset.new' ? 'font-medium' : 'text-ink-muted'}>{e.message}</span>
                    </li>
                  ))}
                  {jobEvents.length === 0 && <li className="text-ink-muted">Job {job.id} by {job.requested_by}: {job.status}</li>}
                </ol>

                {chart.length > 0 && (
                  <div className="mt-6">
                    <h3 className="panel-title">Average cells per field, before and after</h3>
                    <div className="mt-3 h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={chart} margin={{ top: 4, right: 8, left: -12, bottom: 0 }} barGap={4}>
                          <CartesianGrid vertical={false} stroke="#D5DCE1" />
                          <XAxis dataKey="name" tick={{ fontSize: 12, fill: '#5B6578' }} axisLine={{ stroke: '#D5DCE1' }} tickLine={false} />
                          <YAxis tick={{ fontSize: 12, fill: '#5B6578' }} axisLine={false} tickLine={false} />
                          <Tooltip cursor={{ fill: '#EDF1F3' }} contentStyle={{ borderRadius: 8, border: '1px solid #D5DCE1', fontSize: 13 }} />
                          <Legend wrapperStyle={{ fontSize: 12 }} />
                          <Bar dataKey="Original count" fill="#9AA3B2" radius={[3, 3, 0, 0]} />
                          <Bar dataKey="Strict recount" fill="#2FA866" radius={[3, 3, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                )}

                {comparison && (
                  <div className="mt-6 rounded-[10px] border border-rule bg-slide p-4">
                    <h3 className="panel-title">What it means for comparing the two sites</h3>
                    <div className="md mt-2 text-sm text-ink-soft"><ReactMarkdown>{comparison.answer}</ReactMarkdown></div>
                  </div>
                )}
              </div>

              <div className="flex flex-col gap-6">
                <section>
                  <h3 className="panel-title">Review before it counts</h3>
                  <p className="mt-1 text-xs text-ink-muted">The person who asked for the re-count can't approve it. Sign out and sign in as someone else to approve.</p>
                  <div className="mt-2"><ReviewQueue kinds={['publish_dataset']} compact emptyText="Nothing waiting. Approved results are shared with the lab." /></div>
                </section>
                <section>
                  <h3 className="panel-title">Who did what</h3>
                  <ol className="mt-2 flex flex-col gap-1.5 text-[13px]">
                    {relevantAudit.map((a) => (
                      <li key={a.seq} className="text-ink-muted"><span className="font-medium text-ink-soft">{a.actor}</span> {a.action} {a.target}</li>
                    ))}
                  </ol>
                </section>
              </div>
            </div>
          )}
        </section>
      </div>

      {job?.dataset_id && (
        <section className="mt-10">
          <h2 className="panel-title">The new results on the map</h2>
          <p className="mt-1 text-sm text-ink-muted">Green lines run from the new results back to every picture they were worked out from.</p>
          <div className="mt-3"><Graph height={420} /></div>
        </section>
      )}
    </div>
  )
}
