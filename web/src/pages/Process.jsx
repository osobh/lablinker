import { useState } from 'react'
import { Lock } from 'lucide-react'
import AgentTimeline from '../components/AgentTimeline'
import Graph, { GraphKey } from '../components/Graph'
import OntologyView from '../components/OntologyView'
import ReviewQueue from '../components/ReviewQueue'
import { useLiveData } from '../lib/live'

const PIPELINE_KINDS = ['link_proposal', 'alias', 'unit', 'missing_images', 'discrepancy', 'sensitive', 'control_quality', 'id_match', 'phenotype', 'format_check']

const TABS = [
  { id: 'graph', label: 'How it connects' },
  { id: 'files', label: 'What was read' },
  { id: 'ontology', label: "The lab's rulebook" },
]

function FilesTable() {
  const [files] = useLiveData('/files', [])
  return (
    <div className="overflow-x-auto rounded-[10px] border border-rule bg-slide">
      <table className="w-full text-sm">
        <thead className="text-left text-ink-muted">
          <tr className="border-b border-rule">
            <th className="px-3 py-2 font-medium">File</th><th className="px-3 py-2 font-medium">Site</th>
            <th className="px-3 py-2 font-medium">Read as</th><th className="px-3 py-2 font-medium">What the helpers read</th>
          </tr>
        </thead>
        <tbody>
          {[...files].reverse().map((f) => {
            const x = f.extracted || {}
            const summary = f.kind === 'cell_image' ? `${x.cell_count} cells (${x.method})`
              : f.kind === 'note' ? ['cell_line', 'treatment', 'dose', 'incubation', 'date'].filter((k) => x[k]).map((k) => `${k.replace('_', ' ')}: ${x[k]}`).join('; ')
              : f.kind === 'table' ? `${x.rows?.length} rows; columns ${x.columns?.join(', ')}`
              : f.kind === 'plot' ? `Plot of ${x.table || 'unknown table'}` : ''
            return (
              <tr key={f.id} className="border-b border-rule/70 last:border-0 align-top">
                <td className="px-3 py-2 font-medium whitespace-nowrap">
                  {f.filename} {f.status === 'quarantined' && <Lock size={12} className="inline text-alert" aria-label="Locked" />}
                </td>
                <td className="px-3 py-2 text-ink-muted">{f.site}</td>
                <td className="px-3 py-2 text-ink-muted whitespace-nowrap">{f.kind.replace('_', ' ')}</td>
                <td className="px-3 py-2 text-ink-muted">{summary}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export default function Process() {
  const [tab, setTab] = useState('graph')
  const [allOpen] = useLiveData('/flags?status=open', [])
  const flags = allOpen.filter((f) => PIPELINE_KINDS.includes(f.kind))

  return (
    <div>
      <p className="text-sm font-medium text-dapi">Step 2</p>
      <h1 className="h-step mt-1">Four helpers sort, connect and check every file</h1>
      <p className="lede mt-3">
        The helpers take turns. They can add anything the lab's rulebook allows. Anything that changes the meaning of the
        data, like a correction or a match between two sites, waits for a person on the right.
      </p>

      <section aria-labelledby="pipeline" className="mt-7">
        <h2 id="pipeline" className="sr-only">The four helpers, in order</h2>
        <AgentTimeline row />
      </section>

      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <section className="min-w-0">
          <div className="flex flex-wrap items-center gap-1 border-b border-rule" role="tablist">
            {TABS.map((t) => (
              <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
                className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === t.id ? 'border-dapi font-semibold text-ink' : 'border-transparent text-ink-muted hover:text-ink'}`}>
                {t.label}
              </button>
            ))}
          </div>
          <div className="mt-4">
            {tab === 'graph' && (
              <>
                <Graph height={620} />
                <div className="mt-3"><GraphKey /></div>
              </>
            )}
            {tab === 'files' && <FilesTable />}
            {tab === 'ontology' && <OntologyView />}
          </div>
        </section>

        <section aria-labelledby="review">
          <h2 id="review" className="panel-title mb-3">
            Waiting for a person {flags.length > 0 && <span className="ml-1 pill bg-flag-tint text-flag">{flags.length}</span>}
          </h2>
          <ReviewQueue kinds={PIPELINE_KINDS}
            emptyText="Upload Site B's files in step 1 and the helpers' findings will appear here." />
        </section>
      </div>
    </div>
  )
}
