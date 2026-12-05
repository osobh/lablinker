import { Link, useNavigate } from 'react-router-dom'
import { useLive, useLiveData } from '../lib/live'
import { fileUrl } from '../lib/api'
import Slide from '../components/Slide'
import { STEPS } from '../components/Shell'

// Copy for the tau scenario, written for a tauopathy research network. Plain words; claims limited to what is built and tested.
const TAU = {
  headline: 'Tau research data, checked and joined up. Every answer shows its source.',
  lede: 'In a research network, protocols sit in lab notebooks, scans in one system and patient lists in another, each with its own IDs and file types. '
    + "Lab Linker's AI helpers read them, line them up and flag what looks wrong, such as a plate whose controls failed. "
    + 'They answer questions like who belongs in a study group, and show the file and row behind every fact. A person approves every change and every share. All the data here is made up. Site A and Site B are two labs in the same research network.',
  cards: [
    ['What it does', 'Reads pictures, typed notes, plate maps and number tables from each lab, and the patient and sample lists from shared sources. Matches the same person across sources that name them differently. Flags a bad control, a wrong unit, a missing picture. Locks away scans that carry a patient\'s name.'],
    ['How you use it', 'Drop in files. Watch the helpers sort and check them. Ask in plain English what a lab used, who is in a study group, or which genes from a screen are worth following up. Download the list and a script that rebuilds it.'],
    ['Why it matters', 'Less time hunting through notebooks and spreadsheets. Every number traces to its file and row. Gene facts come from public databases with a link each. Private details stay away from the AI, and nothing is shared until a second person says yes.'],
  ],
  caption: 'A helper counting seeded cells in one of Site A\'s microscope pictures. Each ring is a cell it found.',
}

export default function Overview() {
  const navigate = useNavigate()
  const { status } = useLive()
  const tau = status?.profile === 'tau' ? TAU : null
  const [files] = useLiveData('/files', [])
  const [experiments] = useLiveData('/experiments', [])
  const siteA = files.filter((f) => f.site === 'A')
  const hero = siteA.find((f) => f.kind === 'cell_image')
  const baseline = experiments.find((e) => e.site === 'A')

  return (
    <div className="max-w-6xl">
      <section className="grid gap-10 lg:grid-cols-[1.05fr_0.95fr] items-center">
        <div>
          <h1 className="text-display font-semibold max-w-[18ch]">{tau ? tau.headline : 'Messy lab files in. Checked, connected answers out.'}</h1>
          <p className="mt-5 text-[1.075rem] leading-relaxed text-ink-soft max-w-[54ch]">
            {tau ? tau.lede : `Imagine two labs ran the same experiment and saved it in different ways: different names, different units,
            files scattered everywhere. Lab Linker's AI helpers read it all, line it up, point out what looks wrong, and
            answer questions about it. A person approves every change.`}
          </p>
          <div className="mt-7 flex flex-wrap items-center gap-3">
            <Link
              to="/upload"
              className="btn-primary px-5 py-2.5 text-[0.95rem]"
              onClick={(e) => {
                if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
                e.preventDefault()
                document.body.classList.add('fade-out')
                setTimeout(() => { navigate('/upload'); document.body.classList.remove('fade-out') }, 260)
              }}
            >Start the demo</Link>
            <span className="text-sm text-ink-muted">About 25 minutes, five steps</span>
          </div>
        </div>
        <div className="max-w-[440px] w-full justify-self-center lg:justify-self-end">
          <Slide file={hero} />
          <p className="mt-3 text-sm text-ink-muted">
            {tau ? tau.caption : "A helper counting cells in one of Site A's microscope pictures. Each ring is a cell it found."}
          </p>
        </div>
      </section>

      <section className="mt-14 grid gap-8 md:grid-cols-3">
        {(tau ? tau.cards : [
          ['What it does', 'Reads the pictures, notes and charts a lab produces. Connects each one to the right experiment. Spots mistakes: a wrong unit, a missing control, a number that disagrees with its own picture. Locks away anything private.'],
          ['How you use it', 'Drop in files. Watch the helpers sort and check them. Ask questions in plain English. Ask for a new calculation. Approve or reject what the helpers suggest.'],
          ['Why it matters', 'No more detective work comparing two sites. Every number can be traced back to the file it came from. Private information stays away from the AI. Nothing changes until a person says yes.'],
        ]).map(([title, text]) => (
          <div key={title} className="rounded-[10px] border border-rule bg-slide p-5">
            <h2 className="text-base font-semibold">{title}</h2>
            <p className="mt-2 text-sm leading-relaxed text-ink-soft">{text}</p>
          </div>
        ))}
      </section>

      <section className="mt-16 grid gap-10 lg:grid-cols-[1fr_1fr]">
        <div>
          <h2 className="text-lg font-semibold">The five steps</h2>
          <ol className="mt-4 flex flex-col divide-y divide-rule border-y border-rule">
            {STEPS.map((s) => (
              <li key={s.path}>
                <Link to={s.path} className="flex items-baseline gap-4 py-3 hover:text-dapi">
                  <span className="w-5 text-sm font-semibold text-ink-faint tabular-nums">{s.n}</span>
                  <span className="font-medium">{s.title}</span>
                  <span className="ml-auto text-sm text-ink-muted">{s.hint}</span>
                </Link>
              </li>
            ))}
          </ol>
        </div>

        <div>
          <h2 className="text-lg font-semibold">Already in the system: Site A's November run</h2>
          {baseline ? (
            <>
              <p className="mt-2 text-sm text-ink-muted">
                {baseline.code}, {baseline.cell_line} cells with {baseline.treatment} at {baseline.dose_value} {baseline.dose_unit} for{' '}
                {baseline.incubation_h} hours. It is the lab's earlier work and it passed every check, so Site B has something to be compared with.
              </p>
              <div className="mt-4 grid grid-cols-4 gap-2">
                {siteA.filter((f) => f.kind === 'cell_image').map((f) => (
                  <figure key={f.id}>
                    <img src={fileUrl(f.id)} alt={f.filename} className="rounded-slide aspect-square object-cover" />
                    <figcaption className="mt-1 text-[11px] text-ink-muted">{f.filename}, {f.extracted?.cell_count} cells</figcaption>
                  </figure>
                ))}
              </div>
              <p className="mt-3 text-xs text-ink-faint">
                Plus {siteA.filter((f) => f.kind !== 'cell_image').map((f) => f.filename).join(', ')}
              </p>
            </>
          ) : <p className="mt-2 text-sm text-ink-muted">Loading Site A's baseline.</p>}
        </div>
      </section>
    </div>
  )
}
